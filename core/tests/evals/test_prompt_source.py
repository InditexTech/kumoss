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
from evals.harness.prompt_source import prompt_source_override
from src.infrastructure.templates._fetcher import remote_fetcher
from src.infrastructure.templates._langfuse_prompts import LangfusePrompts


class TestPromptSource(unittest.IsolatedAsyncioTestCase):
    async def test_seed_mode_serves_prompts_policies_and_descriptions(self) -> None:
        with prompt_source_override("seed"):
            requests_body = await remote_fetcher.fetch(
                prompt_name="requests",
                scope="general",
                type="guidelines",
                tag="development",
            )
            self.assertTrue(requests_body.strip())

            policy_body, revision = await remote_fetcher.fetch_versioned(
                prompt_name="compliance",
                scope="aws",
                type="policies",
                tag="development",
            )
            self.assertIn("package kumoss.providers.aws", policy_body)
            self.assertEqual(revision, "aws/policies/compliance@1")

            descriptions = await remote_fetcher.descriptions(
                scope="aws",
                type="resources",
                tag="development",
            )
            self.assertIn("s3_bucket", descriptions)
            self.assertTrue(descriptions["s3_bucket"])

    async def test_langfuse_label_mode_overrides_environment_tag(self) -> None:
        mem = InMemoryLangfuseTransport()
        mem.add_prompt(
            "general/guidelines/requests",
            "production text",
            labels=("production", "development"),
        )
        mem.add_prompt(
            "general/guidelines/requests",
            "experiment v2 text",
            labels=("exp-v2",),
        )
        mem.add_prompt(
            "aws/resources/s3_bucket",
            "bucket prompt v2",
            labels=("exp-v2",),
            config={"description": "Encrypted S3 bucket v2"},
        )
        prompts_client = LangfusePrompts(
            "http://langfuse.invalid/",
            DEFAULT_PUBLIC_KEY,
            DEFAULT_SECRET_KEY,
            transport=mem.as_httpx_transport(),
        )

        with prompt_source_override("langfuse:exp-v2", langfuse_prompts=prompts_client):
            text, rev = await remote_fetcher.fetch_versioned(
                prompt_name="requests",
                scope="general",
                type="guidelines",
                tag="development",
            )
            self.assertEqual(text, "experiment v2 text")
            self.assertEqual(rev, "general/guidelines/requests@2")

            descriptions = await remote_fetcher.descriptions(
                scope="aws",
                type="resources",
                tag="development",
            )
            self.assertEqual(descriptions, {"s3_bucket": "Encrypted S3 bucket v2"})

    def test_invalid_source_raises_value_error(self) -> None:
        with self.assertRaises(ValueError), prompt_source_override("unknown"):
            pass
        with self.assertRaises(ValueError), prompt_source_override("langfuse:"):
            pass
