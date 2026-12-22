# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import time
import unittest
from dataclasses import dataclass

import evals  # noqa: F401 - ensures bootstrap env defaults
from evals.harness.otel_bridge import scenario_trace_context
from evals.harness.recording_tracer import RecordingTracer
from evals.models import ScenarioSpec
from opentelemetry.trace import INVALID_SPAN
from src.domains.dto import (
    LLMMetadata,
    LLMResponseDTO,
    PromptTemplateDTO,
    ToolCallDTO,
    ToolResultDTO,
)
from src.shared.constants import PromptsLibrary


@dataclass
class _FakeTerraformResult:
    ok: bool
    summary: str


class TestRecordingTracer(unittest.TestCase):
    def test_records_chains_duplicates_nudges_and_dropped_spans(self) -> None:
        tracer = RecordingTracer(delegate=None)

        span1 = tracer.trace_chain(
            prompt=PromptTemplateDTO(type=PromptsLibrary.IAC_GENERATOR, prompt="sys"),
            query="Create S3",
        )
        self.assertIs(span1, INVALID_SPAN)

        now_ns = time.time_ns()
        response1 = LLMResponseDTO(
            text="",
            metadata=LLMMetadata(
                input_tokens=100,
                output_tokens=40,
                finish_reason="tool_use",
                model="anthropic/claude-sonnet-5",
            ),
            tool_calls=[
                ToolCallDTO(
                    id="tc1", name="read_file", parameters={"target_file": "main.tf"}
                )
            ],
        )
        _ = tracer.trace_llm(
            start_time=now_ns,
            model="anthropic/claude-sonnet-5",
            invocation_params={},
            response=response1,
            msg="Create S3",
        )

        _ = tracer.trace_tool(
            start_time=now_ns,
            output=ToolResultDTO(
                name="read_file",
                tool_call_id="tc1",
                success=False,
                result=None,
                error_message="not found",
            ),
            tool_call=ToolCallDTO(
                id="tc1", name="read_file", parameters={"target_file": "main.tf"}
            ),
        )

        # Simulate duplicate rejection injected by ToolOrchestrationService into msg
        dup_result = ToolResultDTO(
            name="read_file",
            tool_call_id="tc2",
            success=False,
            result=None,
            error_message="Duplicate call: this exact read_file call was already made",
        )
        response2 = LLMResponseDTO(
            text="done",
            metadata=LLMMetadata(
                input_tokens=150,
                output_tokens=50,
                finish_reason="end_turn",
                model="anthropic/claude-sonnet-5",
            ),
            tool_calls=[],
        )
        _ = tracer.trace_llm(
            start_time=now_ns,
            model="anthropic/claude-sonnet-5",
            invocation_params={},
            response=response2,
            msg=[dup_result],
            notice="Tool budget exhausted",
        )

        # Second chain that never finishes (e.g. ToolExecutionsExceeded)
        _ = tracer.trace_chain(
            prompt=PromptTemplateDTO(
                type=PromptsLibrary.TARGET_GENERATOR, prompt="sys"
            ),
            query="targets",
        )
        _ = tracer.trace_chain_output(span1, "completed summary")

        _ = tracer.trace_terraform(
            _FakeTerraformResult(ok=False, summary="syntax error"),
            operation="plan",
            start_time=now_ns,
        )
        _ = tracer.trace_terraform(
            _FakeTerraformResult(ok=True, summary="Plan: 1 to add"),
            operation="plan",
            start_time=now_ns,
        )

        summary = tracer.summarize(converged=True, total_latency_ms=420.5)
        self.assertTrue(summary.converged)
        self.assertEqual(summary.validation_iterations, 2)
        self.assertEqual(summary.llm_turns, 2)
        self.assertEqual(summary.tool_calls_total, 1)
        self.assertEqual(summary.tool_errors, 1)
        self.assertEqual(summary.duplicate_tool_calls, 1)
        self.assertEqual(summary.nudges_triggered, 1)
        self.assertEqual(summary.input_tokens, 250)
        self.assertEqual(summary.output_tokens, 90)
        self.assertEqual(summary.total_tokens, 340)
        self.assertEqual(summary.chains_started, 2)
        self.assertEqual(summary.chains_completed, 1)

    def test_otel_bridge_disabled_yields_noop_handle(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "noop-trace",
                "name": "Noop",
                "tier": "tier1",
                "target": "requests_filter",
                "query": "hello",
            }
        )
        with scenario_trace_context(
            spec, session_id="sess-1", run_name="run-1", enabled=False
        ) as handle:
            self.assertIsNone(handle.trace_id)
            handle.set_output({"ok": True})
            handle.set_error("none")
