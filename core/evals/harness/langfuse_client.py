# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Async Langfuse v4 REST client for Datasets, Dataset Runs, and Scores.

Uses ``httpx.AsyncClient`` directly (zero new dependencies; never installs the
``langfuse`` Python SDK).
"""

from __future__ import annotations

from types import TracebackType
from typing import Any, Literal, Self

import httpx
from src.shared.config import system_config

LangfuseScoreDataType = Literal["NUMERIC", "BOOLEAN", "CATEGORICAL"]


class LangfuseEvalClient:
    """Thin async REST client for Langfuse v4 dataset and score management."""

    def __init__(
        self,
        base_url: str,
        public_key: str,
        secret_key: str,
        *,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url: str = base_url.rstrip("/")
        self._client: httpx.AsyncClient = httpx.AsyncClient(
            base_url=f"{self._base_url}/api/public/",
            auth=httpx.BasicAuth(public_key, secret_key),
            timeout=timeout,
            transport=transport,
        )

    @classmethod
    def from_system_config(
        cls, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> LangfuseEvalClient:
        telemetry = system_config.telemetry
        return cls(
            base_url=telemetry.langfuse_url,
            public_key=telemetry.public_key,
            secret_key=telemetry.secret_key,
            transport=transport,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        _ = (exc_type, exc_val, exc_tb)
        await self.close()

    async def close(self) -> None:
        await self._client.aclose()

    async def health_check(self) -> bool:
        """Return True when Langfuse health and authenticated prompts read succeed."""
        try:
            health = await self._client.get("health")
            if health.status_code != 200:
                return False
            auth_check = await self._client.get("v2/prompts", params={"limit": 1})
            return auth_check.status_code == 200
        except httpx.HTTPError:
            return False

    async def upsert_dataset(
        self,
        name: str,
        description: str,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        """Create or update a Langfuse dataset (``POST /api/public/v2/datasets``)."""
        response = await self._client.post(
            "v2/datasets",
            json={
                "name": name,
                "description": description,
                "metadata": metadata,
            },
        )
        _ = response.raise_for_status()
        return response.json()

    async def upsert_dataset_item(
        self,
        dataset_name: str,
        item_id: str,
        input_payload: Any,
        expected_output: Any,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        """Idempotently upsert one dataset item using a project-unique ``item_id``."""
        response = await self._client.post(
            "dataset-items",
            json={
                "datasetName": dataset_name,
                "id": item_id,
                "input": input_payload,
                "expectedOutput": expected_output,
                "metadata": metadata,
                "status": "ACTIVE",
            },
        )
        _ = response.raise_for_status()
        return response.json()

    async def create_dataset_run_item(
        self,
        run_name: str,
        run_description: str,
        dataset_item_id: str,
        trace_id: str,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        """Link a scenario trace to a dataset item inside a named Langfuse experiment run."""
        response = await self._client.post(
            "dataset-run-items",
            json={
                "runName": run_name,
                "runDescription": run_description,
                "datasetItemId": dataset_item_id,
                "traceId": trace_id,
                "metadata": metadata,
            },
        )
        _ = response.raise_for_status()
        return response.json()

    async def create_score(
        self,
        score_id: str,
        name: str,
        data_type: LangfuseScoreDataType,
        *,
        trace_id: str | None = None,
        value: float | None = None,
        string_value: str | None = None,
        comment: str | None = None,
        dataset_run_id: str | None = None,
    ) -> None:
        """Upload one typed score attached to either ``trace_id`` or ``dataset_run_id``.

        Langfuse v4 rejects payloads that specify both ``traceId`` and
        ``datasetRunId`` (400 Bad Request). Per-scenario scores attach to
        ``trace_id``; run-level aggregate scores attach to ``dataset_run_id``.
        """
        if bool(trace_id) == bool(dataset_run_id):
            raise ValueError(
                "Exactly one of 'trace_id' or 'dataset_run_id' must be provided"
            )

        payload: dict[str, Any] = {
            "id": score_id,
            "name": name,
            "dataType": data_type,
        }
        if trace_id:
            payload["traceId"] = trace_id
        elif dataset_run_id:
            payload["datasetRunId"] = dataset_run_id

        if data_type == "BOOLEAN":
            payload["value"] = 1 if value else 0
        elif data_type == "NUMERIC":
            if value is None:
                raise ValueError(f"NUMERIC score '{name}' requires value")
            payload["value"] = float(value)
        elif data_type == "CATEGORICAL":
            if not string_value:
                raise ValueError(f"CATEGORICAL score '{name}' requires string_value")
            payload["stringValue"] = string_value

        if comment:
            payload["comment"] = comment

        response = await self._client.post("scores", json=payload)
        if response.is_error:
            raise httpx.HTTPStatusError(
                f"Langfuse POST /scores failed ({response.status_code}): {response.text}",
                request=response.request,
                response=response,
            )
