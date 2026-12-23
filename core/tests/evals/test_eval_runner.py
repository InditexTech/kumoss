# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any, override
from unittest.mock import AsyncMock, patch

import evals  # noqa: F401 - ensures bootstrap env defaults
from evals.cli import _cmd_doctor, build_parser
from evals.factory import EvalAppFactory, EvalRunConfig
from evals.harness.in_memory_langfuse import (
    DEFAULT_PUBLIC_KEY,
    DEFAULT_SECRET_KEY,
    InMemoryLangfuseTransport,
)
from evals.harness.langfuse_client import LangfuseEvalClient
from evals.harness.otel_bridge import ExperimentAttr, build_eval_tracer_provider
from evals.models import ScenarioSpec
from evals.runner import EvalRunner
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from src.domains.dto import (
    LLMMetadata,
    LLMResponseDTO,
    ToolCallDTO,
    ToolDefinitionDTO,
    ToolResultDTO,
)
from src.domains.entities.history import History
from src.domains.interfaces.llm_interface import ILLMProvider
from src.domains.services.tracer_service import trace_llm


class _ScriptedLLM(ILLMProvider):
    def __init__(self, handler: Callable[[int, Any], LLMResponseDTO]) -> None:
        self._handler: Callable[[int, Any], LLMResponseDTO] = handler
        self._last_invocation_params: dict[str, Any] | None = {}
        self.turn: int = 0

    @property
    def model(self) -> str:
        return "mock/scripted"

    @trace_llm
    @override
    async def inference(
        self,
        msg: str | list[ToolResultDTO],
        system_prompt: str | None = None,
        tools: list[ToolDefinitionDTO] | None = None,
        history: History | None = None,
        thinking: bool = False,
        notice: str | None = None,
    ) -> LLMResponseDTO:
        _ = (system_prompt, tools, history, thinking, notice)
        self.turn += 1
        return self._handler(self.turn, msg)


def _tool_response(name: str, params: dict[str, Any], call_id: str) -> LLMResponseDTO:
    return LLMResponseDTO(
        text="",
        metadata=LLMMetadata(
            input_tokens=50,
            output_tokens=25,
            finish_reason="tool_use",
            model="mock/scripted",
        ),
        tool_calls=[ToolCallDTO(id=call_id, name=name, parameters=params)],
    )


class TestEvalRunner(unittest.IsolatedAsyncioTestCase):
    async def test_runs_tier1_requests_filter_and_publishes_to_langfuse(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "runner-rf-accept",
                "name": "Accept S3 creation",
                "tier": "tier1",
                "target": "requests_filter",
                "tags": ["aws"],
                "query": "Create an encrypted AWS S3 bucket named logs",
                "context": {"providers": [{"provider": "aws"}]},
                "assertions": {
                    "requests_filter": {"expected_accepted": True},
                    "trajectory": {"must_converge": True, "max_llm_turns": 2},
                },
            }
        )

        mock_llm = _ScriptedLLM(
            lambda _turn, _msg: _tool_response(
                "requests_filter",
                {"status": True, "explanation": "Valid IaC request."},
                "rf-1",
            )
        )
        mem = InMemoryLangfuseTransport()
        config = EvalRunConfig(
            prompt_source="seed",
            langfuse_mode="on",
            run_name="test-run-rf",
            enable_judge=False,
        )
        factory = EvalAppFactory(
            config, main_llm_provider=mock_llm, small_llm_provider=mock_llm
        )

        exporter = InMemorySpanExporter()
        otel_provider = build_eval_tracer_provider(
            extra_processors=[SimpleSpanProcessor(exporter)],
            export_otlp=False,
        )

        with tempfile.TemporaryDirectory() as tmp:
            async with LangfuseEvalClient(
                base_url="http://langfuse.invalid/",
                public_key=DEFAULT_PUBLIC_KEY,
                secret_key=DEFAULT_SECRET_KEY,
                transport=mem.as_httpx_transport(),
            ) as lf_client:
                runner = EvalRunner(
                    config,
                    factory=factory,
                    langfuse_client=lf_client,
                    otel_provider=otel_provider,
                    workspaces_base_dir=Path(tmp),
                )
                report = await runner.run([spec])

        self.assertEqual(report.total, 1)
        self.assertEqual(report.passed, 1)
        self.assertEqual(report.failed, 0)
        res = report.results[0]
        self.assertTrue(res.passed)
        self.assertIsNotNone(res.trace_id)
        expected_exp_id = "test-run-rf:kumoss/tier1/requests_filter"
        self.assertEqual(res.experiment_id, expected_exp_id)
        self.assertIn("kumoss/tier1/requests_filter", mem.datasets)
        dataset_id = mem.datasets["kumoss/tier1/requests_filter"]["id"]
        self.assertIn("test-run-rf:runner-rf-accept:overall_passed", mem.scores)
        self.assertFalse(
            any(path == "/api/public/dataset-run-items" for _, path in mem.requests)
        )

        spans = exporter.get_finished_spans()
        self.assertGreaterEqual(len(spans), 2)
        root_spans = [s for s in spans if s.name == "Eval - runner-rf-accept"]
        self.assertEqual(len(root_spans), 1)
        root = root_spans[0]
        root_span_id_hex = format(root.context.span_id, "016x")
        root_attrs = dict(root.attributes or {})
        self.assertEqual(root_attrs[ExperimentAttr.ID], expected_exp_id)
        self.assertEqual(
            root_attrs[ExperimentAttr.NAME], "test-run-rf (tier1/requests_filter)"
        )
        self.assertEqual(root_attrs[ExperimentAttr.DATASET_ID], dataset_id)
        self.assertEqual(
            root_attrs[ExperimentAttr.ITEM_ID],
            "kumoss/tier1/requests_filter:runner-rf-accept",
        )
        self.assertEqual(
            root_attrs[ExperimentAttr.ITEM_ROOT_OBSERVATION_ID], root_span_id_hex
        )
        self.assertIn(ExperimentAttr.ITEM_EXPECTED_OUTPUT, root_attrs)
        self.assertIn(ExperimentAttr.DESCRIPTION, root_attrs)

        # Child spans inherit langfuse.experiment.* via BaggageSpanProcessor
        child_spans = [s for s in spans if s.name != "Eval - runner-rf-accept"]
        self.assertTrue(child_spans)
        for child in child_spans:
            c_attrs = dict(child.attributes or {})
            self.assertEqual(c_attrs[ExperimentAttr.ID], expected_exp_id)
            self.assertEqual(c_attrs[ExperimentAttr.DATASET_ID], dataset_id)
            self.assertEqual(
                c_attrs[ExperimentAttr.ITEM_ROOT_OBSERVATION_ID], root_span_id_hex
            )

    async def test_runs_tier2_generate_validate_self_repair_offline_hcl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixtures_dir = root / "fixtures"
            broken_repo = fixtures_dir / "repos" / "broken_s3"
            broken_repo.mkdir(parents=True)
            (broken_repo / "main.tf").write_text(
                'resource "aws_s3_bucket" "logs" {\n  bucket = "broken\n',
                encoding="utf-8",
            )

            spec = ScenarioSpec.model_validate(
                {
                    "id": "runner-t2-repair",
                    "name": "Self-repair broken HCL",
                    "tier": "tier2",
                    "target": "generate_validate",
                    "tags": ["aws", "self-repair"],
                    "query": "Fix main.tf so it defines a valid encrypted S3 bucket",
                    "context": {
                        "providers": [{"provider": "aws"}],
                        "repo_fixture": "broken_s3",
                        "selected_resources": ["s3_bucket"],
                        "terraform_mode": "offline_hcl",
                        "max_validation_iteration": 3,
                    },
                    "assertions": {
                        "hcl": {
                            "must_parse_all_tf": True,
                            "required_resources": [
                                {
                                    "type": "aws_s3_bucket",
                                    "name": "logs",
                                    "attributes": {"bucket": "fixed-logs-bucket"},
                                }
                            ],
                        },
                        "trajectory": {
                            "must_converge": True,
                            "max_validation_iterations": 2,
                        },
                    },
                }
            )

            # Iteration 1 writes still-broken HCL -> offline_hcl rejects -> Iteration 2 fixes it
            def _script(turn: int, _msg: Any) -> LLMResponseDTO:
                if turn == 1:
                    return _tool_response(
                        "write_to_file",
                        {
                            "target_file": "main.tf",
                            "content": 'resource "aws_s3_bucket" "logs" {\n  bucket = "still-broken\n',
                        },
                        "c1",
                    )
                if turn == 2:
                    return _tool_response(
                        "task_complete",
                        {"status": "done", "summary": "First attempt"},
                        "c2",
                    )
                if turn == 3:
                    return _tool_response(
                        "write_to_file",
                        {
                            "target_file": "main.tf",
                            "content": (
                                'resource "aws_s3_bucket" "logs" {\n'
                                '  bucket = "fixed-logs-bucket"\n'
                                "}\n"
                            ),
                        },
                        "c3",
                    )
                return _tool_response(
                    "task_complete",
                    {"status": "done", "summary": "Repaired HCL syntax"},
                    "c4",
                )

            mock_llm = _ScriptedLLM(_script)
            config = EvalRunConfig(
                prompt_source="seed",
                langfuse_mode="off",
                run_name="test-run-repair",
                enable_judge=False,
            )
            factory = EvalAppFactory(
                config, main_llm_provider=mock_llm, small_llm_provider=mock_llm
            )
            runner = EvalRunner(
                config,
                factory=factory,
                fixtures_dir=fixtures_dir,
                workspaces_base_dir=root / "work",
            )
            report = await runner.run([spec])

        self.assertEqual(report.passed, 1)
        res = report.results[0]
        self.assertTrue(res.passed)
        self.assertEqual(res.trajectory.validation_iterations, 2)
        self.assertIsNone(res.trace_id)

    def test_cli_parser_supports_all_subcommands_and_flags(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "run",
                "--tier",
                "tier2",
                "--target",
                "generate_validate",
                "--tag",
                "aws",
                "--prompts",
                "langfuse:exp-v2",
                "--langfuse",
                "off",
                "--main-model",
                "anthropic/claude-sonnet-4-6",
                "--no-judge",
                "--terraform-mode",
                "offline_hcl",
                "--concurrency",
                "4",
                "--keep-workspaces",
            ]
        )
        self.assertEqual(args.command, "run")
        self.assertEqual(args.tier, "tier2")
        self.assertEqual(args.prompts, "langfuse:exp-v2")
        self.assertEqual(args.langfuse, "off")
        self.assertTrue(args.no_judge)
        self.assertEqual(args.concurrency, 4)
        self.assertTrue(args.keep_workspaces)

    async def test_doctor_handles_boolean_keys_in_environment(self) -> None:
        with (
            patch(
                "evals.cli._probe_http",
                new=AsyncMock(return_value=(True, "HTTP 200")),
            ),
            patch(
                "evals.cli.LangfuseEvalClient.health_check",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "evals.cli.litellm.validate_environment",
                return_value={"keys_in_environment": True, "missing_keys": []},
            ),
        ):
            rc = await _cmd_doctor()
        self.assertEqual(rc, 0)
