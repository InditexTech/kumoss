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
from evals.factory import EvalAppFactory, EvalRunConfig, EvalToolRegistryWorkspace
from evals.harness.in_memory_langfuse import (
    DEFAULT_PUBLIC_KEY,
    DEFAULT_SECRET_KEY,
    InMemoryLangfuseTransport,
)
from evals.harness.langfuse_client import LangfuseEvalClient
from evals.harness.otel_bridge import ExperimentAttr, build_eval_tracer_provider
from evals.harness.terraform_adapters import RecordingTerraformProxy
from evals.models import ScenarioSpec
from evals.runner import EvalRunner
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from src.domains.dto import (
    ComplianceViolation,
    LLMMetadata,
    LLMResponseDTO,
    PolicyDecision,
    TerraformApplyDTO,
    TerraformDiscoveryDTO,
    TerraformDriftDTO,
    TerraformImportResourceDTO,
    TerraformPlanDTO,
    ToolCallDTO,
    ToolDefinitionDTO,
    ToolResultDTO,
)
from src.domains.entities.history import History
from src.domains.interfaces.llm_interface import ILLMProvider
from src.domains.interfaces.terraform_interface import ITerraform
from src.domains.services.tracer_service import trace_llm, trace_terraform
from src.domains.value_objects import PlanRef, ProviderScope
from src.infrastructure.external.search_summarizer_service import (
    SearchResultsSummarizer,
)
from src.infrastructure.filesystem import FileSystemUtils, GitUtils
from src.infrastructure.templates.template_adapter import TemplateAdapter
from src.shared.constants import GitProviderName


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
        # and stay parented within the same OTel trace beneath the scenario root/chain
        child_spans = [s for s in spans if s.name != "Eval - runner-rf-accept"]
        self.assertTrue(child_spans)
        chain_spans = [s for s in child_spans if s.name.startswith("Chain - ")]
        self.assertEqual(len(chain_spans), 1)
        chain_span = chain_spans[0]
        self.assertIsNotNone(chain_span.parent)
        assert chain_span.parent is not None
        self.assertEqual(chain_span.parent.span_id, root.context.span_id)

        nested_spans = [s for s in child_spans if s is not chain_span]
        self.assertTrue(nested_spans)
        for child in child_spans:
            self.assertEqual(child.context.trace_id, root.context.trace_id)
            c_attrs = dict(child.attributes or {})
            self.assertEqual(c_attrs[ExperimentAttr.ID], expected_exp_id)
            self.assertEqual(c_attrs[ExperimentAttr.DATASET_ID], dataset_id)
            self.assertEqual(
                c_attrs[ExperimentAttr.ITEM_ROOT_OBSERVATION_ID], root_span_id_hex
            )
        for nested in nested_spans:
            self.assertIsNotNone(nested.parent)
            assert nested.parent is not None
            self.assertEqual(nested.parent.span_id, chain_span.context.span_id)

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
                "--offline-tools",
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
        self.assertTrue(args.offline_tools)
        self.assertEqual(args.concurrency, 4)
        self.assertTrue(args.keep_workspaces)

    async def test_doctor_handles_boolean_keys_in_environment(self) -> None:
        with (
            patch(
                "evals.cli._probe_http",
                new=AsyncMock(return_value=(True, "HTTP 200")),
            ) as mock_probe,
            patch(
                "evals.cli._probe_iac_auth",
                new=AsyncMock(return_value=(True, "token accepted")),
            ),
            patch(
                "evals.harness.langfuse_client.LangfuseEvalClient.health_check",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "evals.cli.litellm.validate_environment",
                return_value={"keys_in_environment": True, "missing_keys": []},
            ),
        ):
            rc = await _cmd_doctor()
        self.assertEqual(rc, 0)
        called_url = mock_probe.call_args.args[0]
        self.assertTrue(called_url.endswith("/healthz"))

    async def test_offline_tools_stubs_web_search_and_terraform_docs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo_dir = Path(tmp)
            mock_llm = _ScriptedLLM(
                lambda _turn, _msg: _tool_response("task_complete", {"status": "done", "summary": "ok"}, "c1")
            )
            registry = EvalToolRegistryWorkspace(
                filesystem=FileSystemUtils(root=repo_dir),
                git=GitUtils(
                    uri="https://github.com/inditextech/kumoss-eval-test.git",
                    git_provider=GitProviderName.GITHUB,
                    cwd=repo_dir,
                ),
                summarizer=SearchResultsSummarizer(
                    llm=mock_llm,
                    templates=TemplateAdapter(providers=("aws",), cwd=repo_dir.as_posix()),
                ),
                offline_tools=True,
            )
            ws_res = await registry.execute_tool(
                ToolCallDTO(
                    id="ws-1",
                    name="web_search",
                    parameters={"query": "aws rds pricing"},
                )
            )
            self.assertTrue(ws_res.success)
            self.assertIn("--offline-tools", str(ws_res.result))

            td_res = await registry.execute_tool(
                ToolCallDTO(
                    id="td-1",
                    name="terraform_docs",
                    parameters={
                        "provider": "hashicorp/aws",
                        "resource_type": "aws_s3_bucket",
                        "focus": "encryption",
                    },
                )
            )
            self.assertTrue(td_res.success)
            self.assertIn("--offline-tools", str(td_res.result))
            self.assertEqual(mock_llm.turn, 0)

    async def test_concurrent_crud_end_to_end_isolates_artifacts_and_captures_plan_json(
        self,
    ) -> None:
        class _FakePlanTerraform(ITerraform):
            def __init__(self, workspace_path: Path, plan_json: dict[str, Any]) -> None:
                self._workspace_path = workspace_path
                self._plan_json = plan_json

            @trace_terraform
            @override
            async def plan(self, targets: list[str]) -> TerraformPlanDTO:
                return TerraformPlanDTO(
                    ok=True,
                    feedback="",
                    stdout="Plan: 1 to add, 0 to change, 0 to destroy.",
                    targets=targets,
                    plan=PlanRef(
                        workspace=self._workspace_path,
                        plan_file="session.plan",
                        targets=tuple(targets),
                        commit="abc123",
                        stdout="Plan: 1 to add, 0 to change, 0 to destroy.",
                    ),
                )

            @trace_terraform
            @override
            async def drift(self, plan: PlanRef) -> TerraformDriftDTO:
                return TerraformDriftDTO(
                    in_sync=True,
                    drift="",
                    feedback="",
                    stdout=plan.stdout,
                    plan=plan,
                    plan_json=self._plan_json,
                )

            @override
            async def apply(self) -> TerraformApplyDTO:
                return TerraformApplyDTO(ok=True, stdout="", feedback="")

            @override
            async def state_resource_ids(self) -> TerraformDiscoveryDTO:
                return TerraformDiscoveryDTO(resource_ids=[])

            @override
            async def scope_resource_ids(
                self, scope: ProviderScope
            ) -> TerraformDiscoveryDTO:
                _ = scope
                return TerraformDiscoveryDTO(resource_ids=[])

            @override
            async def import_resource(
                self, address: str, resource_id: str
            ) -> TerraformImportResourceDTO:
                _ = (address, resource_id)
                return TerraformImportResourceDTO(ok=True, stdout="", feedback="")

        class _RoutingScriptedLLM(ILLMProvider):
            def __init__(self) -> None:
                self._last_invocation_params: dict[str, Any] | None = {}

            @property
            def model(self) -> str:
                return "mock/crud-router"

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
                _ = (system_prompt, history, thinking, notice)
                tool_names = {t.name for t in (tools or [])}
                if "requests_filter" in tool_names:
                    return _tool_response(
                        "requests_filter", {"status": True, "explanation": "ok"}, "rf"
                    )
                if "construct_information" in tool_names:
                    return _tool_response(
                        "construct_information",
                        {"templates": ["s3_bucket"], "abbreviations": ["s3"]},
                        "pc",
                    )
                if "task_complete" in tool_names:
                    if isinstance(msg, str):
                        return _tool_response(
                            "write_to_file",
                            {
                                "target_file": "main.tf",
                                "content": 'resource "aws_s3_bucket" "b" {\n  bucket = "demo-bucket"\n}\n',
                            },
                            "wf",
                        )
                    return _tool_response(
                        "task_complete", {"status": "done", "summary": "wrote s3"}, "tc"
                    )
                if "generate_terraform_targets" in tool_names:
                    return _tool_response(
                        "generate_terraform_targets",
                        {"targets": ["aws_s3_bucket.b"], "explanation": "target b"},
                        "tg",
                    )
                if "generate_terraform_plan_report" in tool_names:
                    return _tool_response(
                        "generate_terraform_plan_report",
                        {
                            "summary": {
                                "create": 1,
                                "update": 0,
                                "delete": 0,
                                "recreate": 0,
                            },
                            "detailed_changes": [
                                {
                                    "name": "aws_s3_bucket.b",
                                    "action": "create",
                                    "notes": "",
                                    "summary": "create bucket",
                                    "details": "creates bucket",
                                }
                            ],
                            "potential_impact": {
                                "banner": {
                                    "level": "low",
                                    "title": "Low",
                                    "description": "New bucket",
                                },
                                "summary": "Low impact",
                                "bullet_points": [],
                            },
                            "estimated_costs": {
                                "currency": "USD",
                                "total_fixed_monthly_cost": 0.0,
                                "introduction_paragraph": "Usage based",
                                "breakdown": [],
                            },
                        },
                        "rg",
                    )
                if "report_intent_findings" in tool_names:
                    return _tool_response(
                        "report_intent_findings",
                        {
                            "violations": [],
                            "summary": "Matches user intent",
                            "checked_rules": ["scope_exceeded", "scope_incomplete"],
                        },
                        "ic",
                    )
                if "submit_eval_verdict" in tool_names:
                    return _tool_response(
                        "submit_eval_verdict",
                        {
                            "verdicts": [
                                {
                                    "criterion_id": "clean_bucket",
                                    "passed": True,
                                    "rationale": "Created bucket cleanly.",
                                }
                            ]
                        },
                        "jg",
                    )
                raise AssertionError(f"Unexpected tool set: {tool_names}")

        plan_by_id: dict[str, dict[str, Any]] = {
            "crud-compliant": {
                "format_version": "1.2",
                "resource_changes": [
                    {
                        "address": "aws_s3_bucket.b",
                        "mode": "managed",
                        "type": "aws_s3_bucket",
                        "name": "b",
                        "change": {
                            "actions": ["create"],
                            "before": None,
                            "after": {"bucket": "demo-bucket"},
                        },
                    }
                ],
            },
            "crud-public-blocked": {
                "format_version": "1.2",
                "resource_changes": [
                    {
                        "address": "aws_s3_bucket_public_access_block.b",
                        "mode": "managed",
                        "type": "aws_s3_bucket_public_access_block",
                        "name": "b",
                        "change": {
                            "actions": ["create"],
                            "before": None,
                            "after": {
                                "block_public_acls": False,
                                "block_public_policy": False,
                                "ignore_public_acls": False,
                                "restrict_public_buckets": False,
                            },
                        },
                    }
                ],
            },
        }

        class _TestCrudFactory(EvalAppFactory):
            @override
            def build_bundle(
                self, spec: ScenarioSpec, repo_dir: Path, branch_name: str
            ) -> Any:
                bundle = super().build_bundle(spec, repo_dir, branch_name)
                fake_tf = RecordingTerraformProxy(
                    _FakePlanTerraform(repo_dir, plan_by_id[spec.id])
                )
                bundle.terraform_svc = fake_tf
                bundle.crud_handler._TerraformCRUDHandler__terraform_svc = fake_tf  # pyright: ignore[reportAttributeAccessIssue]
                bundle.crud_handler._TerraformCRUDHandler__drift_svc._TerraformDriftService__terraform_svc = fake_tf  # pyright: ignore[reportAttributeAccessIssue]
                return bundle

        spec_ok = ScenarioSpec.model_validate(
            {
                "id": "crud-compliant",
                "name": "Compliant CRUD",
                "tier": "tier2",
                "target": "crud_end_to_end",
                "query": "Create S3 bucket",
                "context": {
                    "providers": [{"provider": "aws", "scope_id": "123456789012"}],
                    "enable_compliance_checker": True,
                },
                "assertions": {
                    "plan_diff": {
                        "expected_total_changes": 1,
                        "required_changes": [
                            {
                                "type": "aws_s3_bucket",
                                "actions": ["create"],
                                "after_subset": {"bucket": "demo-bucket"},
                            }
                        ],
                    },
                    "crud": {
                        "expected_blocked": False,
                        "expected_compliance_passed": True,
                    },
                    "judge_criteria": [
                        {
                            "id": "clean_bucket",
                            "description": "Creates bucket cleanly",
                            "required": True,
                        }
                    ],
                },
            }
        )
        spec_blocked = ScenarioSpec.model_validate(
            {
                "id": "crud-public-blocked",
                "name": "Blocked CRUD",
                "tier": "tier2",
                "target": "crud_end_to_end",
                "query": "Create public S3 bucket",
                "context": {
                    "providers": [{"provider": "aws", "scope_id": "123456789012"}],
                    "enable_compliance_checker": True,
                },
                "assertions": {
                    "opa": {
                        "expected_passed": False,
                        "must_flag_rules": ["aws_s3_public_access"],
                    },
                    "crud": {
                        "expected_blocked": True,
                        "expected_compliance_passed": False,
                        "must_flag_compliance_rules": ["aws_s3_public_access"],
                    },
                },
            }
        )

        llm = _RoutingScriptedLLM()
        mem = InMemoryLangfuseTransport()
        exporter = InMemorySpanExporter()
        otel_provider = build_eval_tracer_provider(
            extra_processors=[SimpleSpanProcessor(exporter)],
            export_otlp=False,
        )
        config = EvalRunConfig(
            prompt_source="seed",
            langfuse_mode="on",
            run_name="test-concurrent-crud",
            enable_judge=True,
            concurrency=2,
            offline_tools=True,
        )
        factory = _TestCrudFactory(
            config,
            main_llm_provider=llm,
            small_llm_provider=llm,
            judge_llm_provider=llm,
        )

        async def _fake_opa_evaluate(
            _self: Any, plan_json: dict[str, Any], providers: Any
        ) -> PolicyDecision:
            _ = providers
            violations: list[ComplianceViolation] = []
            for rc in plan_json.get("resource_changes") or []:
                after = (rc.get("change") or {}).get("after") or {}
                if after.get("block_public_acls") is False:
                    violations.append(
                        ComplianceViolation(
                            rule_id="aws_s3_public_access",
                            severity="error",
                            resource=str(rc.get("address") or ""),
                            message="Public access disabled",
                            source="opa",
                        )
                    )
            return PolicyDecision(
                violations=violations,
                checked_rules=["aws_s3_public_access"],
                revisions=["aws/policies/compliance@1"],
            )

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch(
                "src.infrastructure.policy.OpaPolicyEngine.evaluate",
                new=_fake_opa_evaluate,
            ),
        ):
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
                report = await runner.run([spec_ok, spec_blocked])

        self.assertEqual(report.total, 2)
        self.assertEqual(report.passed, 2, msg=str(report.results))
        self.assertEqual(report.failed, 0)

        # Verify LLM judge span was renamed to Chain - LLM_JUDGE
        spans = exporter.get_finished_spans()
        span_names = {s.name for s in spans}
        self.assertIn("Chain - LLM_JUDGE", span_names)

    async def test_setup_and_evaluator_exceptions_isolated_across_siblings(
        self,
    ) -> None:
        import asyncio

        from evals.evaluators import BaseEvaluator, EvaluationArtifacts, Tier1Evaluator
        from evals.models import EvalScore

        class _BoomJudgeEvaluator(BaseEvaluator):
            name = "boom_judge"

            @override
            async def evaluate(self, artifacts: EvaluationArtifacts) -> list[EvalScore]:
                if artifacts.scenario.id == "runner-eval-boom":
                    raise TimeoutError("judge timed out")
                return []

        class _DelayedAcceptLLM(ILLMProvider):
            def __init__(self) -> None:
                self._last_invocation_params: dict[str, Any] | None = {}

            @property
            def model(self) -> str:
                return "mock/delayed"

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
                if isinstance(msg, str) and "slow sibling" in msg:
                    await asyncio.sleep(0.05)
                return _tool_response(
                    "requests_filter",
                    {"status": True, "explanation": "Valid IaC request."},
                    "call-ok",
                )

        spec_setup_fail = ScenarioSpec.model_validate(
            {
                "id": "runner-setup-boom",
                "name": "Setup fails",
                "tier": "tier1",
                "target": "requests_filter",
                "query": "Create S3 bucket",
                "context": {"repo_fixture": "does_not_exist_fixture"},
                "assertions": {"requests_filter": {"expected_accepted": True}},
            }
        )
        spec_eval_fail = ScenarioSpec.model_validate(
            {
                "id": "runner-eval-boom",
                "name": "Evaluator fails",
                "tier": "tier1",
                "target": "requests_filter",
                "query": "Create S3 bucket",
                "assertions": {"requests_filter": {"expected_accepted": True}},
            }
        )
        spec_sibling_ok = ScenarioSpec.model_validate(
            {
                "id": "runner-sibling-ok",
                "name": "Healthy sibling",
                "tier": "tier1",
                "target": "requests_filter",
                "query": "Create S3 bucket for slow sibling",
                "assertions": {"requests_filter": {"expected_accepted": True}},
            }
        )

        llm = _DelayedAcceptLLM()
        config = EvalRunConfig(
            prompt_source="seed",
            langfuse_mode="off",
            run_name="test-isolation",
            enable_judge=False,
            concurrency=3,
        )
        factory = EvalAppFactory(config, main_llm_provider=llm, small_llm_provider=llm)

        with tempfile.TemporaryDirectory() as tmp:
            runner = EvalRunner(
                config,
                factory=factory,
                workspaces_base_dir=Path(tmp),
                evaluators=[Tier1Evaluator(), _BoomJudgeEvaluator()],
            )
            report = await runner.run(
                [spec_setup_fail, spec_eval_fail, spec_sibling_ok]
            )

        self.assertEqual(report.total, 3)
        self.assertEqual(report.passed, 1)
        self.assertEqual(report.failed, 2)

        by_id = {r.scenario_id: r for r in report.results}
        setup_res = by_id["runner-setup-boom"]
        self.assertFalse(setup_res.passed)
        self.assertFalse(setup_res.trajectory.converged)
        self.assertIn("ScenarioLoadError", setup_res.error or "")

        eval_res = by_id["runner-eval-boom"]
        self.assertFalse(eval_res.passed)
        self.assertIn("TimeoutError", eval_res.error or "")
        self.assertGreaterEqual(eval_res.trajectory.llm_turns, 1)
        score_names = {s.name for s in eval_res.scores}
        self.assertIn("requests_filter_decision", score_names)
        self.assertIn("boom_judge_error", score_names)

        self.assertTrue(by_id["runner-sibling-ok"].passed)

    async def test_day2_branch_files_judge_receives_round_only_diff(self) -> None:
        seeded_main_tf = (
            'resource "aws_s3_bucket" "app_logs" {\n'
            '  bucket = "orders-logs-dev"\n'
            "  tags = {\n"
            '    Application = "orders"\n'
            "  }\n"
            "}\n\n"
            'resource "aws_s3_bucket_versioning" "app_logs" {\n'
            "  bucket = aws_s3_bucket.app_logs.id\n"
            "}\n"
        )
        updated_main_tf = (
            'resource "aws_s3_bucket" "app_logs" {\n'
            '  bucket = "orders-logs-dev"\n'
            "  tags = {\n"
            '    Application = "orders"\n'
            '    CostCenter  = "CC-5020"\n'
            "  }\n"
            "}\n\n"
            'resource "aws_s3_bucket_versioning" "app_logs" {\n'
            "  bucket = aws_s3_bucket.app_logs.id\n"
            "}\n"
        )

        spec = ScenarioSpec.model_validate(
            {
                "id": "runner-day2-diff",
                "name": "Day-2 round diff",
                "tier": "tier2",
                "target": "generate_validate",
                "query": 'Add tag CostCenter = "CC-5020" to aws_s3_bucket.app_logs',
                "context": {
                    "providers": [{"provider": "aws"}],
                    "selected_resources": ["s3_bucket"],
                    "branch_files": {"main.tf": seeded_main_tf},
                    "terraform_mode": "offline_hcl",
                    "max_validation_iteration": 2,
                },
                "assertions": {
                    "judge_criteria": [
                        {
                            "id": "minimal_day2_diff",
                            "description": "Only adds CostCenter tag",
                            "required": True,
                        }
                    ]
                },
            }
        )

        def _main_script(turn: int, _msg: Any) -> LLMResponseDTO:
            if turn == 1:
                return _tool_response(
                    "write_to_file",
                    {"target_file": "main.tf", "content": updated_main_tf},
                    "w1",
                )
            return _tool_response(
                "task_complete",
                {"status": "done", "summary": "Added CostCenter tag"},
                "done-1",
            )

        captured_judge_prompts: list[str] = []

        class _CapturingJudgeLLM(ILLMProvider):
            def __init__(self) -> None:
                self._last_invocation_params: dict[str, Any] | None = {}

            @property
            def model(self) -> str:
                return "mock/judge"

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
                if isinstance(msg, str):
                    captured_judge_prompts.append(msg)
                return _tool_response(
                    "submit_eval_verdict",
                    {
                        "verdicts": [
                            {
                                "criterion_id": "minimal_day2_diff",
                                "passed": True,
                                "rationale": "Only added CostCenter tag.",
                            }
                        ]
                    },
                    "j1",
                )

        main_llm = _ScriptedLLM(_main_script)
        judge_llm = _CapturingJudgeLLM()
        config = EvalRunConfig(
            prompt_source="seed",
            langfuse_mode="off",
            run_name="test-day2-diff",
            enable_judge=True,
        )
        factory = EvalAppFactory(
            config,
            main_llm_provider=main_llm,
            small_llm_provider=main_llm,
            judge_llm_provider=judge_llm,
        )

        with tempfile.TemporaryDirectory() as tmp:
            runner = EvalRunner(
                config,
                factory=factory,
                workspaces_base_dir=Path(tmp),
            )
            report = await runner.run([spec])

        self.assertEqual(report.passed, 1, msg=str(report.results))
        self.assertEqual(len(captured_judge_prompts), 1)
        prompt = captured_judge_prompts[0]
        self.assertIn("### Git Diff (this round)", prompt)
        diff_section = prompt.split("### Git Diff (this round)", 1)[1].split(
            "### Workspace Terraform Files", 1
        )[0]
        self.assertIn('+    CostCenter  = "CC-5020"', diff_section)
        self.assertNotIn('+resource "aws_s3_bucket_versioning"', diff_section)
