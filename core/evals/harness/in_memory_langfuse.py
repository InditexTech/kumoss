# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Self-contained in-memory Langfuse HTTP transport for offline evals and tests.

Never imports anything from ``tests.*`` because ``.dockerignore`` strips
``**/tests`` from container images. Supports both Langfuse Prompt Management v2
endpoints (used by ``--prompts seed``) and Datasets/Scores endpoints (used in
unit tests and dry runs).
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote
from uuid import uuid4

import httpx

DEFAULT_PUBLIC_KEY = "pk-lf-eval"
DEFAULT_SECRET_KEY = "sk-lf-eval"


@dataclass
class _PromptVersionRecord:
    version: int
    body: Any
    type: str
    labels: set[str] = field(default_factory=set)
    config: dict[str, Any] = field(default_factory=dict)


class InMemoryLangfuseTransport:
    """In-memory implementation of the Langfuse Public REST API slice used by evals."""

    def __init__(
        self,
        *,
        public_key: str = DEFAULT_PUBLIC_KEY,
        secret_key: str = DEFAULT_SECRET_KEY,
    ) -> None:
        self.public_key: str = public_key
        self.secret_key: str = secret_key
        self.prompts: dict[str, list[_PromptVersionRecord]] = {}
        self.datasets: dict[str, dict[str, Any]] = {}
        self.dataset_items: dict[str, dict[str, Any]] = {}
        self.dataset_runs: dict[tuple[str, str], str] = {}
        self.dataset_run_items: list[dict[str, Any]] = []
        self.scores: dict[str, dict[str, Any]] = {}
        self.requests: list[tuple[str, str]] = []

    def add_prompt(
        self,
        name: str,
        body: Any,
        labels: tuple[str, ...] = (),
        *,
        prompt_type: str = "text",
        config: dict[str, Any] | None = None,
    ) -> int:
        versions = self.prompts.setdefault(name, [])
        number = len(versions) + 1
        self._move_labels(name, set(labels))
        versions.append(
            _PromptVersionRecord(
                version=number,
                body=body,
                type=prompt_type,
                labels=set(labels),
                config=dict(config or {}),
            )
        )
        return number

    def prompt_labels(self, name: str) -> dict[str, int]:
        found = {
            label: v.version for v in self.prompts.get(name, []) for label in v.labels
        }
        if self.prompts.get(name):
            found["latest"] = self.prompts[name][-1].version
        return found

    def as_httpx_transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.raw_path.decode().split("?")[0]
        self.requests.append((request.method, path))

        if request.method == "GET" and path == "/api/public/health":
            return httpx.Response(200, json={"status": "OK"})

        expected = base64.b64encode(
            f"{self.public_key}:{self.secret_key}".encode()
        ).decode()
        if request.headers.get("authorization") != f"Basic {expected}":
            return httpx.Response(401, json={"message": "Unauthorized"})

        if path.startswith("/api/public/v2/prompts"):
            return self._handle_prompts(request, path)
        if path.startswith("/api/public/v2/datasets"):
            return self._handle_datasets(request, path)
        if path == "/api/public/dataset-items":
            return self._handle_dataset_items(request)
        if path == "/api/public/dataset-run-items":
            return self._handle_dataset_run_items(request)
        if path == "/api/public/scores":
            return self._handle_scores(request)
        return httpx.Response(404, json={"message": f"Unknown endpoint {path}"})

    # --- Prompt API ---------------------------------------------------------

    def _move_labels(self, name: str, labels: set[str]) -> None:
        for v in self.prompts.get(name, []):
            v.labels -= labels

    def _prompt_payload(self, name: str, v: _PromptVersionRecord) -> dict[str, Any]:
        labels = sorted(v.labels)
        if v is self.prompts[name][-1]:
            labels.append("latest")
        return {
            "name": name,
            "version": v.version,
            "type": v.type,
            "prompt": v.body,
            "labels": labels,
            "tags": [],
            "config": v.config,
        }

    def _handle_prompts(self, request: httpx.Request, path: str) -> httpx.Response:
        prefix = "/api/public/v2/prompts"
        parts = [unquote(p) for p in path[len(prefix) :].split("/") if p]
        if request.method == "GET" and not parts:
            label = request.url.params.get("label")
            names = [
                n
                for n in sorted(self.prompts)
                if label is None or label in self.prompt_labels(n)
            ]
            limit = int(request.url.params.get("limit") or 50)
            page = int(request.url.params.get("page") or 1)
            page_items = names[(page - 1) * limit : page * limit]
            return httpx.Response(
                200,
                json={
                    "data": [{"name": n} for n in page_items],
                    "meta": {
                        "page": page,
                        "limit": limit,
                        "totalPages": max(1, -(-len(names) // limit)),
                        "totalItems": len(names),
                    },
                },
            )
        if request.method == "GET" and len(parts) == 1:
            name = parts[0]
            label = request.url.params.get("label") or "production"
            versions = self.prompts.get(name)
            if not versions:
                return httpx.Response(404, json={"message": "Prompt not found"})
            if label == "latest":
                return httpx.Response(
                    200, json=self._prompt_payload(name, versions[-1])
                )
            for v in versions:
                if label in v.labels:
                    return httpx.Response(200, json=self._prompt_payload(name, v))
            return httpx.Response(404, json={"message": "Prompt label not found"})
        if request.method == "POST" and not parts:
            body = json.loads(request.content)
            labels: tuple[str, ...] = tuple(str(x) for x in (body.get("labels") or ()))
            if "latest" in labels:
                return httpx.Response(400, json={"message": "latest is reserved"})
            number = self.add_prompt(
                body["name"],
                body["prompt"],
                labels,
                prompt_type=body.get("type", "text"),
                config=body.get("config"),
            )
            return httpx.Response(
                201,
                json=self._prompt_payload(
                    body["name"], self.prompts[body["name"]][number - 1]
                ),
            )
        if request.method == "PATCH" and len(parts) == 3 and parts[1] == "versions":
            name = parts[0]
            number = int(parts[2])
            body = json.loads(request.content)
            labels_set: set[str] = {str(x) for x in (body.get("newLabels") or ())}
            if "latest" in labels_set:
                return httpx.Response(400, json={"message": "latest is reserved"})
            versions = self.prompts.get(name, [])
            if not 0 < number <= len(versions):
                return httpx.Response(404, json={"message": "Prompt version not found"})
            self._move_labels(name, labels_set)
            versions[number - 1].labels |= labels_set
            return httpx.Response(
                200, json=self._prompt_payload(name, versions[number - 1])
            )
        return httpx.Response(405, json={"message": "Method not allowed"})

    # --- Dataset & Score API ------------------------------------------------

    def _handle_datasets(self, request: httpx.Request, path: str) -> httpx.Response:
        prefix = "/api/public/v2/datasets"
        parts = [unquote(p) for p in path[len(prefix) :].split("/") if p]
        if request.method == "POST" and not parts:
            body = json.loads(request.content)
            name = body["name"]
            existing = self.datasets.get(name)
            dataset = {
                "id": existing["id"] if existing else f"ds-{uuid4().hex[:12]}",
                "name": name,
                "description": body.get("description", ""),
                "metadata": body.get("metadata") or {},
            }
            self.datasets[name] = dataset
            return httpx.Response(200, json=dataset)
        if request.method == "GET" and len(parts) == 1:
            name = parts[0]
            dataset = self.datasets.get(name)
            if dataset is None:
                return httpx.Response(404, json={"message": "Dataset not found"})
            return httpx.Response(200, json=dataset)
        return httpx.Response(405, json={"message": "Method not allowed"})

    def _handle_dataset_items(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            body = json.loads(request.content)
            dataset_name = body["datasetName"]
            if dataset_name not in self.datasets:
                return httpx.Response(
                    404, json={"message": f"Dataset '{dataset_name}' not found"}
                )
            item_id = body.get("id") or f"item-{uuid4().hex[:12]}"
            item = {
                "id": item_id,
                "datasetName": dataset_name,
                "input": body.get("input"),
                "expectedOutput": body.get("expectedOutput"),
                "metadata": body.get("metadata") or {},
                "status": body.get("status", "ACTIVE"),
            }
            self.dataset_items[item_id] = item
            return httpx.Response(200, json=item)
        if request.method == "GET":
            dataset_name = request.url.params.get("datasetName")
            items = [
                item
                for item in self.dataset_items.values()
                if dataset_name is None or item["datasetName"] == dataset_name
            ]
            return httpx.Response(
                200,
                json={
                    "data": items,
                    "meta": {
                        "page": 1,
                        "limit": len(items) or 50,
                        "totalPages": 1,
                        "totalItems": len(items),
                    },
                },
            )
        return httpx.Response(405, json={"message": "Method not allowed"})

    def _handle_dataset_run_items(self, request: httpx.Request) -> httpx.Response:
        if request.method != "POST":
            return httpx.Response(405, json={"message": "Method not allowed"})
        body = json.loads(request.content)
        item_id = body["datasetItemId"]
        item = self.dataset_items.get(item_id)
        if item is None:
            return httpx.Response(
                404, json={"message": f"Dataset item '{item_id}' not found"}
            )
        run_key = (item["datasetName"], body["runName"])
        run_id = self.dataset_runs.setdefault(run_key, f"run-{uuid4().hex[:12]}")
        record: dict[str, Any] = {
            "id": f"dri-{uuid4().hex[:12]}",
            "datasetRunId": run_id,
            "datasetRunName": body["runName"],
            "runDescription": body.get("runDescription", ""),
            "datasetItemId": item_id,
            "traceId": body["traceId"],
            "metadata": body.get("metadata") or {},
        }
        self.dataset_run_items.append(record)
        return httpx.Response(200, json=record)

    def _handle_scores(self, request: httpx.Request) -> httpx.Response:
        if request.method != "POST":
            return httpx.Response(405, json={"message": "Method not allowed"})
        body = json.loads(request.content)
        targets = [k for k in ("traceId", "sessionId", "datasetRunId") if body.get(k)]
        if len(targets) != 1:
            return httpx.Response(
                400,
                json={
                    "message": (
                        "Score must reference exactly one of traceId, sessionId, "
                        + f"or datasetRunId (got {targets})"
                    )
                },
            )
        score_id = body.get("id") or f"score-{uuid4().hex[:12]}"
        record = {**body, "id": score_id}
        self.scores[score_id] = record
        return httpx.Response(200, json={"id": score_id})
