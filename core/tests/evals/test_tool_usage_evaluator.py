# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import time
import unittest

import evals  # noqa: F401 - ensures bootstrap env defaults
from evals.evaluators import EvaluationArtifacts, ToolUsageEvaluator
from evals.harness.recording_tracer import RecordingTracer, ToolCallRecord
from evals.models import ScenarioSpec, TrajectorySummary
from src.domains.dto import PromptTemplateDTO, ToolCallDTO, ToolResultDTO
from src.shared.constants import PromptsLibrary


class TestToolUsageEvaluator(unittest.IsolatedAsyncioTestCase):
    async def test_passing_tool_usage_checks_across_all_six_dimensions(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "tu-pass",
                "name": "Tool usage pass",
                "tier": "tier2",
                "target": "generate_validate",
                "query": "Update tags in main.tf",
                "assertions": {
                    "tool_usage": {
                        "chain": "IAC_GENERATOR",
                        "must_call": ["list_dir", "read_file", "replace_in_file"],
                        "must_not_call": ["delete_file", "web_search"],
                        "required_order": [
                            ["list_dir", "read_file", "replace_in_file"],
                            ["replace_in_file", "task_complete"],
                        ],
                        "max_calls_per_tool": {"read_file": 2, "replace_in_file": 2},
                        "max_errors_per_tool": {"read_file": 0, "replace_in_file": 1},
                        "expected_calls": [
                            {
                                "name": "read_file",
                                "parameters": {"target_file": "glob:*.tf"},
                                "must_succeed": True,
                            },
                            {
                                "name": "replace_in_file",
                                "parameters": {"target_file": "main.tf"},
                                "must_succeed": True,
                            },
                        ],
                        "forbidden_calls": [
                            {
                                "name": "terraform_docs",
                                "parameters": {"version": "regex:[~><=]"},
                            }
                        ],
                    }
                },
            }
        )

        calls = [
            # Other chain call should be ignored by chain="IAC_GENERATOR"
            ToolCallRecord(
                name="web_search",
                success=True,
                error_message=None,
                latency_ms=10.0,
                parameters={"query": "aws pricing"},
                chain_type="REPORT_GENERATOR",
            ),
            ToolCallRecord(
                name="list_dir",
                success=True,
                error_message=None,
                latency_ms=5.0,
                parameters={"relative_workspace_path": "."},
                chain_type="IAC_GENERATOR",
            ),
            ToolCallRecord(
                name="read_file",
                success=True,
                error_message=None,
                latency_ms=5.0,
                parameters={"target_file": "main.tf"},
                chain_type="IAC_GENERATOR",
            ),
            ToolCallRecord(
                name="replace_in_file",
                success=False,
                error_message="SEARCH block mismatch",
                latency_ms=8.0,
                parameters={"target_file": "main.tf", "diff": "bad"},
                chain_type="IAC_GENERATOR",
            ),
            ToolCallRecord(
                name="replace_in_file",
                success=True,
                error_message=None,
                latency_ms=9.0,
                parameters={"target_file": "main.tf", "diff": "good"},
                chain_type="IAC_GENERATOR",
            ),
            ToolCallRecord(
                name="task_complete",
                success=True,
                error_message=None,
                latency_ms=1.0,
                parameters={"status": "done", "summary": "Updated main.tf"},
                chain_type="IAC_GENERATOR",
            ),
        ]

        scores = await ToolUsageEvaluator().evaluate(
            EvaluationArtifacts(
                scenario=spec,
                trajectory=TrajectorySummary(),
                tool_calls=calls,
            )
        )
        by_name = {s.name: s for s in scores}
        self.assertEqual(
            set(by_name),
            {
                "tool_usage_required",
                "tool_usage_no_forbidden",
                "tool_usage_order",
                "tool_usage_per_tool_limits",
                "tool_usage_expected_calls",
                "tool_usage_forbidden_calls",
            },
        )
        self.assertTrue(all(s.passed for s in scores))

    async def test_detects_missing_order_limit_and_forbidden_failed_call(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "tu-fail",
                "name": "Tool usage fail",
                "tier": "tier2",
                "target": "generate_validate",
                "query": "Repair main.tf",
                "assertions": {
                    "tool_usage": {
                        "must_call": ["diff_history"],
                        "must_not_call": ["delete_file"],
                        "required_order": [["read_file", "write_to_file"]],
                        "max_calls_per_tool": {"write_to_file": 1},
                        "max_errors_per_tool": {"read_file": 0},
                        "expected_calls": [
                            {
                                "name": "read_file",
                                "parameters": {"target_file": "main.tf"},
                                "must_succeed": True,
                            }
                        ],
                        "forbidden_calls": [
                            {
                                "name": "terraform_docs",
                                "parameters": {"version": "regex:[~><=]"},
                            }
                        ],
                    }
                },
            }
        )

        calls = [
            ToolCallRecord(
                name="write_to_file",
                success=True,
                error_message=None,
                latency_ms=4.0,
                parameters={"target_file": "main.tf", "content": ""},
                chain_type="IAC_GENERATOR",
            ),
            ToolCallRecord(
                name="write_to_file",
                success=True,
                error_message=None,
                latency_ms=4.0,
                parameters={"target_file": "main.tf", "content": ""},
                chain_type="IAC_GENERATOR",
            ),
            # read_file called AFTER write_to_file AND failed -> breaks order, error budget, and expected_calls
            ToolCallRecord(
                name="read_file",
                success=False,
                error_message="404",
                latency_ms=2.0,
                parameters={"target_file": "main.tf"},
                chain_type="IAC_GENERATOR",
            ),
            ToolCallRecord(
                name="delete_file",
                success=True,
                error_message=None,
                latency_ms=2.0,
                parameters={"target_file": "old.tf"},
                chain_type="IAC_GENERATOR",
            ),
            # Failed forbidden call must STILL be caught
            ToolCallRecord(
                name="terraform_docs",
                success=False,
                error_message="Not found",
                latency_ms=50.0,
                parameters={
                    "provider": "hashicorp/aws",
                    "resource_type": "aws_s3_bucket",
                    "version": "~> 5.0",
                },
                chain_type="IAC_GENERATOR",
            ),
        ]

        scores = await ToolUsageEvaluator().evaluate(
            EvaluationArtifacts(
                scenario=spec,
                trajectory=TrajectorySummary(),
                tool_calls=calls,
            )
        )
        self.assertEqual(len(scores), 6)
        self.assertTrue(all(not s.passed for s in scores))

    def test_recording_tracer_captures_tool_parameters_and_chain_type(self) -> None:
        tracer = RecordingTracer(delegate=None)
        _ = tracer.trace_chain(
            prompt=PromptTemplateDTO(type=PromptsLibrary.IAC_GENERATOR, prompt="sys"),
            query="Update main.tf",
        )
        _ = tracer.trace_tool(
            start_time=time.time_ns(),
            output=ToolResultDTO(
                name="read_file",
                tool_call_id="tc-1",
                success=True,
                result={"file": "main.tf", "content": ""},
            ),
            tool_call=ToolCallDTO(
                id="tc-1",
                name="read_file",
                parameters={"target_file": "main.tf"},
            ),
        )
        self.assertEqual(len(tracer.tool_calls), 1)
        self.assertEqual(tracer.tool_calls[0].chain_type, "IAC_GENERATOR")
        self.assertEqual(tracer.tool_calls[0].parameters, {"target_file": "main.tf"})
