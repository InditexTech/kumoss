# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import time
import unittest
from dataclasses import dataclass

import evals  # noqa: F401 - ensures bootstrap env defaults
from evals.harness.otel_bridge import (
    build_eval_tracer_provider,
    eval_telemetry_provider,
    scenario_trace_context,
)
from evals.harness.recording_tracer import (
    EvalToolOrchestrationService,
    RecordingTracer,
    SubInferenceLLMWrapper,
)
from evals.models import ScenarioSpec
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import INVALID_SPAN, Span, StatusCode
from src.domains.dto import (
    LLMMetadata,
    LLMResponseDTO,
    PromptTemplateDTO,
    ToolCallDTO,
    ToolDefinitionDTO,
    ToolResultDTO,
)
from src.domains.entities.history import History
from src.domains.interfaces.llm_interface import ILLMProvider
from src.domains.services.tracer_service import TracerService, trace_llm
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
        self.assertIsInstance(span1, Span)
        self.assertIsNot(span1, INVALID_SPAN)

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
        # 1 traced tool error + 1 untraced duplicate ToolResultDTO captured from msg
        self.assertEqual(summary.tool_calls_total, 2)
        self.assertEqual(summary.tool_errors, 2)
        self.assertEqual(summary.duplicate_tool_calls, 1)
        self.assertEqual(summary.nudges_triggered, 1)
        self.assertEqual(summary.input_tokens, 250)
        self.assertEqual(summary.output_tokens, 90)
        self.assertEqual(summary.total_tokens, 340)
        self.assertEqual(summary.chains_started, 2)
        self.assertEqual(summary.chains_completed, 1)
        self.assertTrue(tracer.chains[0].completed)
        self.assertFalse(tracer.chains[1].completed)

    def test_sub_inference_wrapper_excludes_summarizer_turns_from_llm_turns(
        self,
    ) -> None:
        import asyncio
        from typing import override

        class _DummyLLM(ILLMProvider):
            def __init__(self) -> None:
                self._last_invocation_params: dict[str, object] | None = {}

            @property
            def model(self) -> str:
                return "mock/small"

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
                _ = (msg, system_prompt, tools, history, thinking, notice)
                return LLMResponseDTO(
                    text="summary",
                    metadata=LLMMetadata(
                        input_tokens=30,
                        output_tokens=10,
                        finish_reason="end_turn",
                        model="mock/small",
                    ),
                    tool_calls=[],
                )

        tracer = RecordingTracer(delegate=None)
        wrapped = SubInferenceLLMWrapper(_DummyLLM())
        token = TracerService.set_current_tracer(tracer)
        try:
            _ = asyncio.run(wrapped.inference("summarize page"))
        finally:
            TracerService.reset_current_tracer(token)

        summary = tracer.summarize(converged=True, total_latency_ms=10.0)
        self.assertEqual(summary.llm_turns, 0)
        self.assertEqual(summary.sub_llm_turns, 1)
        self.assertEqual(summary.total_tokens, 40)

    def test_otel_bridge_disabled_yields_noop_handle(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "noop-trace",
                "name": "Noop",
                "tier": "tier1",
                "target": "requests_filter",
                "query": "hello",
                "assertions": {
                    "requests_filter": {"expected_accepted": False},
                },
            }
        )
        with scenario_trace_context(
            spec, session_id="sess-1", run_name="run-1", enabled=False
        ) as handle:
            self.assertIsNone(handle.trace_id)
            handle.set_output({"ok": True})
            handle.set_error("none")

    def test_scenario_trace_context_preserves_recorded_error_status(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "trace-err-status",
                "name": "Trace error status",
                "tier": "tier1",
                "target": "requests_filter",
                "query": "hello",
                "assertions": {
                    "requests_filter": {"expected_accepted": False},
                },
            }
        )
        exporter = InMemorySpanExporter()
        provider = build_eval_tracer_provider(
            extra_processors=[SimpleSpanProcessor(exporter)],
            export_otlp=False,
        )
        with eval_telemetry_provider(enabled=True, provider=provider):
            with scenario_trace_context(
                spec, session_id="sess-err", run_name="run-1", enabled=True
            ) as err_handle:
                err_handle.set_error("RuntimeError: boom")

            with scenario_trace_context(
                spec, session_id="sess-ok", run_name="run-1", enabled=True
            ) as ok_handle:
                ok_handle.set_output({"passed": True})

        spans = exporter.get_finished_spans()
        self.assertEqual(len(spans), 2)
        err_span, ok_span = spans
        self.assertEqual(err_span.status.status_code, StatusCode.ERROR)
        self.assertEqual(err_span.status.description, "RuntimeError: boom")
        self.assertEqual(ok_span.status.status_code, StatusCode.OK)

    def test_terminal_batch_duplicate_recorded_without_double_counting(self) -> None:
        import asyncio
        from typing import Any, override

        from src.domains.interfaces.tool_registry_interface import IToolRegistry
        from src.domains.services.llm_service import LLMOrchestrationService
        from src.shared.constants import ToolContext

        class _MinimalRegistry(IToolRegistry):
            def __init__(self) -> None:
                self._read_tool = ToolDefinitionDTO(
                    name="read_file",
                    description="Read file",
                    parameters={
                        "type": "object",
                        "properties": {"target_file": {"type": "string"}},
                        "required": ["target_file"],
                    },
                    context=ToolContext.WORKSPACE_INSPECTION,
                    single_use=False,
                    mutates_workspace=False,
                )
                self._done_tool = ToolDefinitionDTO(
                    name="task_complete",
                    description="Finish task",
                    parameters={
                        "type": "object",
                        "properties": {"summary": {"type": "string"}},
                        "required": ["summary"],
                    },
                    context=ToolContext.GENERAL_TASK_COMPLETION,
                    single_use=False,
                    mutates_workspace=False,
                )

            @override
            def get_available_tools(
                self, context: ToolContext
            ) -> list[ToolDefinitionDTO]:
                if context == ToolContext.WORKSPACE_INSPECTION:
                    return [self._read_tool]
                return [self._done_tool]

            @override
            def get_tool_definition(self, tool_name: str) -> ToolDefinitionDTO:
                return (
                    self._read_tool if tool_name == "read_file" else self._done_tool
                )

            @override
            async def execute_tool(self, tool_call: ToolCallDTO) -> ToolResultDTO:
                return ToolResultDTO(
                    name=tool_call.name,
                    tool_call_id=tool_call.id,
                    success=True,
                    result={"ok": True},
                    error_message=None,
                )

            @override
            def validate_tool_parameters(
                self, tool_name: str, parameters: dict[str, Any]
            ) -> bool:
                _ = (tool_name, parameters)
                return True

        class _BatchingLLM(ILLMProvider):
            def __init__(self) -> None:
                self._last_invocation_params: dict[str, Any] | None = {}
                self.turn: int = 0

            @property
            def model(self) -> str:
                return "mock/main"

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
                _ = (msg, system_prompt, tools, history, thinking, notice)
                self.turn += 1
                if self.turn == 1:
                    # First read succeeds; second identical read in same turn is rejected
                    # and followed by another LLM turn (tests deduplication).
                    calls = [
                        ToolCallDTO(
                            id="c1",
                            name="read_file",
                            parameters={"target_file": "main.tf"},
                        ),
                        ToolCallDTO(
                            id="c2",
                            name="read_file",
                            parameters={"target_file": "main.tf"},
                        ),
                    ]
                else:
                    # Terminal batch: duplicate read_file + task_complete -> no next turn!
                    calls = [
                        ToolCallDTO(
                            id="c3",
                            name="read_file",
                            parameters={"target_file": "main.tf"},
                        ),
                        ToolCallDTO(
                            id="c4",
                            name="task_complete",
                            parameters={"summary": "Done"},
                        ),
                    ]
                return LLMResponseDTO(
                    text="",
                    metadata=LLMMetadata(
                        input_tokens=10,
                        output_tokens=5,
                        finish_reason="tool_use",
                        model=self.model,
                    ),
                    tool_calls=calls,
                )

        async def _run() -> RecordingTracer:
            tracer = RecordingTracer(delegate=None)
            tool_svc = EvalToolOrchestrationService(tool_registry=_MinimalRegistry())
            llm = _BatchingLLM()
            llm_svc = LLMOrchestrationService(
                main_llm_provider=llm,
                small_llm_provider=llm,
                tool_service=tool_svc,
            )
            token = TracerService.set_current_tracer(tracer)
            try:
                _ = await llm_svc.generate(
                    query="Inspect main.tf",
                    tools=tool_svc.get_available_tools(ToolContext.WORKSPACE_INSPECTION),
                    sentinel_tool=tool_svc.get_sentinel_tool(
                        ToolContext.GENERAL_TASK_COMPLETION
                    ),
                    prompt=PromptTemplateDTO(
                        type=PromptsLibrary.IAC_GENERATOR, prompt="sys"
                    ),
                )
            finally:
                TracerService.reset_current_tracer(token)
            return tracer

        tracer = asyncio.run(_run())
        summary = tracer.summarize(converged=True, total_latency_ms=50.0)
        # c1 (traced read_file) + c2 (dup, non-terminal) + c3 (dup, terminal) + c4 (task_complete)
        self.assertEqual(summary.tool_calls_total, 4)
        self.assertEqual(summary.tool_errors, 2)
        self.assertEqual(summary.duplicate_tool_calls, 2)
        self.assertEqual(
            [tc.name for tc in tracer.tool_calls],
            ["read_file", "read_file", "read_file", "task_complete"],
        )
