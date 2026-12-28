# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import unittest

import evals  # noqa: F401 - ensures bootstrap env defaults
from evals.harness.in_memory_langfuse import (
    DEFAULT_PUBLIC_KEY,
    DEFAULT_SECRET_KEY,
    InMemoryLangfuseTransport,
)
from evals.harness.langfuse_client import LangfuseEvalClient


class TestLangfuseEvalClient(unittest.IsolatedAsyncioTestCase):
    async def test_dataset_and_score_lifecycle(self) -> None:
        mem = InMemoryLangfuseTransport()
        async with LangfuseEvalClient(
            base_url="http://langfuse.invalid/",
            public_key=DEFAULT_PUBLIC_KEY,
            secret_key=DEFAULT_SECRET_KEY,
            transport=mem.as_httpx_transport(),
        ) as client:
            self.assertTrue(await client.health_check())

            ds = await client.upsert_dataset(
                name="kumoss/tier1/requests_filter",
                description="Requests filter scenarios",
                metadata={"tier": "tier1"},
            )
            self.assertEqual(ds["name"], "kumoss/tier1/requests_filter")
            self.assertTrue(ds["id"])

            item = await client.upsert_dataset_item(
                dataset_name="kumoss/tier1/requests_filter",
                item_id="kumoss/tier1/requests_filter:rf-1",
                input_payload={"query": "Create S3"},
                expected_output={"expected_accepted": True},
                metadata={"tags": ["aws"]},
            )
            self.assertEqual(item["id"], "kumoss/tier1/requests_filter:rf-1")

            # Idempotent upsert keeps the same item id
            item_again = await client.upsert_dataset_item(
                dataset_name="kumoss/tier1/requests_filter",
                item_id="kumoss/tier1/requests_filter:rf-1",
                input_payload={"query": "Create S3 updated"},
                expected_output={"expected_accepted": True},
                metadata={"tags": ["aws"]},
            )
            self.assertEqual(item_again["id"], item["id"])
            self.assertEqual(len(mem.dataset_items), 1)

            await client.create_score(
                score_id="s-bool",
                trace_id="0" * 31 + "1",
                name="converged",
                data_type="BOOLEAN",
                value=1.0,
                comment="Converged on first try",
            )
            await client.create_score(
                score_id="s-num",
                trace_id="0" * 31 + "1",
                name="latency_ms",
                data_type="NUMERIC",
                value=123.4,
            )
            await client.create_score(
                score_id="s-cat",
                trace_id="0" * 31 + "1",
                name="outcome",
                data_type="CATEGORICAL",
                string_value="PASS",
            )
            with self.assertRaises(ValueError):
                await client.create_score(
                    score_id="s-invalid",
                    trace_id="0" * 31 + "1",
                    dataset_run_id="run-1",
                    name="both_targets",
                    data_type="NUMERIC",
                    value=1.0,
                )

        self.assertEqual(mem.scores["s-bool"]["value"], 1)
        self.assertEqual(mem.scores["s-bool"]["dataType"], "BOOLEAN")
        self.assertNotIn("datasetRunId", mem.scores["s-bool"])
        self.assertEqual(mem.scores["s-num"]["value"], 123.4)
        self.assertEqual(mem.scores["s-cat"]["value"], "PASS")
        self.assertNotIn("stringValue", mem.scores["s-cat"])

    async def test_in_memory_transport_rejects_malformed_categorical_score(
        self,
    ) -> None:
        import httpx

        mem = InMemoryLangfuseTransport()
        async with httpx.AsyncClient(
            base_url="http://langfuse.invalid/api/public/",
            auth=httpx.BasicAuth(DEFAULT_PUBLIC_KEY, DEFAULT_SECRET_KEY),
            transport=mem.as_httpx_transport(),
        ) as raw_client:
            resp = await raw_client.post(
                "scores",
                json={
                    "id": "s-bad-cat",
                    "traceId": "0" * 31 + "1",
                    "name": "outcome",
                    "dataType": "CATEGORICAL",
                    "stringValue": "PASS",
                },
            )
        self.assertEqual(resp.status_code, 400)
