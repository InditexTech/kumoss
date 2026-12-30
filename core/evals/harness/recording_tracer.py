# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""``ITracer`` wrapper recording agent trajectory metrics and optionally forwarding to Langfuse."""

from __future__ import annotations

import time
from collections.abc import Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, cast, final, override

from opentelemetry.trace import (
    INVALID_SPAN,
    INVALID_SPAN_CONTEXT,
    NonRecordingSpan,
    Span,
)
from src.domains.dto import (
    LLMResponseDTO,
    ToolCallDTO,
    ToolDefinitionDTO,
    ToolResultDTO,
)
from src.domains.entities.history import History
from src.domains.entities.tool_loop_state import ToolLoopState
from src.domains.interfaces.llm_interface import ILLMProvider
from src.domains.interfaces.tracer_interface import ITracer, TracedTerraformResult
from src.domains.services.tool_service import ToolOrchestrationService
from src.domains.services.tracer_service import TracerService

from evals.models import TrajectorySummary

_DUPLICATE_PREFIX = "Duplicate call:"
_NO_TOOL_NUDGE_PREFIX = "You replied without calling a tool"

in_sub_inference: ContextVar[bool] = ContextVar("eval_in_sub_inference", default=False)


@final
class _NoopSpan(NonRecordingSpan):
    """Unique no-op span handle returned per chain when telemetry delegation is off."""

    def __init__(self) -> None:
        super().__init__(INVALID_SPAN_CONTEXT)


@final
class SubInferenceLLMWrapper(ILLMProvider):
    """Tags auxiliary tool LLM calls (e.g. SearchResultsSummarizer) as sub-inferences."""

    def __init__(self, inner: ILLMProvider) -> None:
        self._inner: ILLMProvider = inner

    @property
    def model(self) -> str:
        return str(getattr(self._inner, "model", ""))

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
        token = in_sub_inference.set(True)
        try:
            return await self._inner.inference(
                msg=msg,
                system_prompt=system_prompt,
                tools=tools,
                history=history,
                thinking=thinking,
                notice=notice,
            )
        finally:
            in_sub_inference.reset(token)


@dataclass
class ChainRecord:
    chain_type: str
    query: str
    completed: bool = False
    output_summary: str | None = None


@dataclass
class LLMCallRecord:
    model: str
    input_tokens: int
    output_tokens: int
    finish_reason: str
    latency_ms: float
    had_nudge: bool
    duplicate_tool_calls: int
    is_sub_inference: bool = False
    tool_call_names: list[str] = field(default_factory=list)


@dataclass
class ToolCallRecord:
    name: str
    success: bool
    error_message: str | None
    latency_ms: float
    parameters: dict[str, Any] = field(default_factory=dict)
    chain_type: str | None = None


@dataclass
class TerraformCallRecord:
    operation: str
    ok: bool
    summary: str
    latency_ms: float


class RecordingTracer(ITracer):
    """Records chains, LLM turns, tool calls, and Terraform operations.

    When ``delegate`` is ``None`` (``--langfuse off``), returns
    ``opentelemetry.trace.INVALID_SPAN`` so callers can safely call
    ``.set_status()`` and ``.end()`` with zero network traffic.
    """

    def __init__(self, delegate: ITracer | None = None) -> None:
        self._delegate: ITracer | None = delegate
        self.chains: list[ChainRecord] = []
        self.llm_calls: list[LLMCallRecord] = []
        self.tool_calls: list[ToolCallRecord] = []
        self.terraform_calls: list[TerraformCallRecord] = []
        self._span_to_chain: dict[int, ChainRecord] = {}
        self._chain_stack: list[ChainRecord] = []
        self._current_chain_type: str | None = None
        self._recorded_tool_call_ids: set[str] = set()
        self._recorded_result_objects: dict[int, ToolResultDTO] = {}
        self._pending_tool_calls: dict[str, tuple[ToolCallDTO, str | None]] = {}
        self._duplicate_tool_calls: int = 0

    @override
    def trace_terraform(
        self,
        terraformDTO: TracedTerraformResult,
        operation: str,
        start_time: int | None = None,
        **kwargs: Any,
    ) -> Span:
        latency_ms = _elapsed_ms(start_time)
        self.terraform_calls.append(
            TerraformCallRecord(
                operation=operation,
                ok=terraformDTO.ok,
                summary=terraformDTO.summary,
                latency_ms=latency_ms,
            )
        )
        if self._delegate is None:
            return INVALID_SPAN
        return self._delegate.trace_terraform(
            terraformDTO,
            operation=operation,
            start_time=start_time,
            **kwargs,
        )

    @override
    def trace_chain(self, **kwargs: Any) -> Span:
        prompt = kwargs.get("prompt")
        chain_type = (
            prompt.type.name
            if prompt is not None and hasattr(prompt, "type")
            else "UNKNOWN"
        )
        record = ChainRecord(
            chain_type=chain_type,
            query=str(kwargs.get("query", "")),
            completed=False,
        )
        self.chains.append(record)
        self._chain_stack.append(record)
        self._current_chain_type = chain_type
        span: Span = (
            self._delegate.trace_chain(**kwargs)
            if self._delegate is not None
            else _NoopSpan()
        )
        self._span_to_chain[id(span)] = record
        return span

    @override
    def trace_chain_output(self, span: Span, output: Any) -> Span:
        record = self._span_to_chain.get(id(span))
        if record is None:
            for candidate in reversed(self.chains):
                if not candidate.completed:
                    record = candidate
                    break
        if record is not None:
            record.completed = True
            record.output_summary = _summarize_output(output)
            if record in self._chain_stack:
                self._chain_stack.remove(record)
            self._current_chain_type = (
                self._chain_stack[-1].chain_type if self._chain_stack else None
            )
        if self._delegate is None:
            return span
        return self._delegate.trace_chain_output(span, output)

    @override
    def trace_llm(
        self,
        start_time: int,
        model: str,
        invocation_params: Any,
        response: LLMResponseDTO,
        **kwargs: Any,
    ) -> Span:
        msg = kwargs.get("msg")
        notice = kwargs.get("notice")
        duplicate_count = self.record_tool_results(msg)
        had_nudge = bool(notice) or (
            isinstance(msg, str) and msg.startswith(_NO_TOOL_NUDGE_PREFIX)
        )
        for tc in response.tool_calls:
            if tc.id:
                self._pending_tool_calls[tc.id] = (tc, self._current_chain_type)
        self.llm_calls.append(
            LLMCallRecord(
                model=model,
                input_tokens=response.metadata.input_tokens,
                output_tokens=response.metadata.output_tokens,
                finish_reason=response.metadata.finish_reason,
                latency_ms=_elapsed_ms(start_time),
                had_nudge=had_nudge,
                duplicate_tool_calls=duplicate_count,
                is_sub_inference=in_sub_inference.get(),
                tool_call_names=[tc.name for tc in response.tool_calls],
            )
        )
        if self._delegate is None:
            return INVALID_SPAN
        return self._delegate.trace_llm(
            start_time=start_time,
            model=model,
            invocation_params=invocation_params,
            response=response,
            **kwargs,
        )

    def record_tool_results(
        self,
        results: Any,
        *,
        tool_calls: Sequence[ToolCallDTO] | None = None,
    ) -> int:
        """Capture untraced tool errors (e.g. duplicates/invalid params) with deduplication.

        Returns the number of newly recorded duplicate tool rejections.
        """
        if not isinstance(results, list):
            return 0
        calls_by_id = {tc.id: tc for tc in (tool_calls or ()) if tc.id}
        new_duplicates = 0
        for idx, item in enumerate(cast(list[Any], results)):
            if not isinstance(item, ToolResultDTO):
                continue
            if id(item) in self._recorded_result_objects:
                continue
            call_id = item.tool_call_id or ""
            if call_id and call_id in self._recorded_tool_call_ids:
                self._recorded_result_objects[id(item)] = item
                continue
            if item.success:
                self._recorded_result_objects[id(item)] = item
                continue

            orig_pair = self._pending_tool_calls.get(call_id) if call_id else None
            orig_call = calls_by_id.get(call_id) if call_id else None
            if orig_call is None and orig_pair is not None:
                orig_call = orig_pair[0]
            if (
                orig_call is None
                and tool_calls is not None
                and idx < len(tool_calls)
                and tool_calls[idx].name == item.name
            ):
                orig_call = tool_calls[idx]
            orig_chain = orig_pair[1] if orig_pair else self._current_chain_type

            self.tool_calls.append(
                ToolCallRecord(
                    name=item.name,
                    success=False,
                    error_message=item.error_message,
                    latency_ms=0.0,
                    parameters=dict(orig_call.parameters) if orig_call else {},
                    chain_type=orig_chain,
                )
            )
            self._recorded_result_objects[id(item)] = item
            if call_id:
                self._recorded_tool_call_ids.add(call_id)
            if (
                isinstance(item.error_message, str)
                and item.error_message.startswith(_DUPLICATE_PREFIX)
            ):
                new_duplicates += 1
                self._duplicate_tool_calls += 1
        return new_duplicates

    @override
    def trace_tool(
        self, start_time: int, output: Any, *args: Any, **kwargs: Any
    ) -> Span:
        tool_call: ToolCallDTO | None = kwargs.get("tool_call")
        name = tool_call.name if tool_call is not None else "undefined"
        params = dict(tool_call.parameters) if tool_call is not None else {}
        success = output.success if isinstance(output, ToolResultDTO) else True
        error_msg = output.error_message if isinstance(output, ToolResultDTO) else None
        call_id = (
            (output.tool_call_id if isinstance(output, ToolResultDTO) else None)
            or (tool_call.id if tool_call is not None else None)
            or ""
        )
        if call_id:
            self._recorded_tool_call_ids.add(call_id)
        if isinstance(output, ToolResultDTO):
            self._recorded_result_objects[id(output)] = output
        self.tool_calls.append(
            ToolCallRecord(
                name=name,
                success=success,
                error_message=error_msg,
                latency_ms=_elapsed_ms(start_time),
                parameters=params,
                chain_type=self._current_chain_type,
            )
        )
        if self._delegate is None:
            return INVALID_SPAN
        return self._delegate.trace_tool(start_time, output, *args, **kwargs)

    def summarize(
        self, *, converged: bool, total_latency_ms: float
    ) -> TrajectorySummary:
        """Aggregate all recorded spans into a ``TrajectorySummary``."""
        input_tokens = sum(c.input_tokens for c in self.llm_calls)
        output_tokens = sum(c.output_tokens for c in self.llm_calls)
        plan_calls = sum(1 for t in self.terraform_calls if t.operation == "plan")
        agent_turns = sum(1 for c in self.llm_calls if not c.is_sub_inference)
        sub_turns = sum(1 for c in self.llm_calls if c.is_sub_inference)
        return TrajectorySummary(
            converged=converged,
            validation_iterations=plan_calls,
            llm_turns=agent_turns,
            sub_llm_turns=sub_turns,
            tool_calls_total=len(self.tool_calls),
            tool_errors=sum(1 for t in self.tool_calls if not t.success),
            duplicate_tool_calls=self._duplicate_tool_calls,
            nudges_triggered=sum(1 for c in self.llm_calls if c.had_nudge),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            latency_ms=round(total_latency_ms, 2),
            chains_started=len(self.chains),
            chains_completed=sum(1 for c in self.chains if c.completed),
        )


@final
class EvalToolOrchestrationService(ToolOrchestrationService):
    """Records rejected tool calls immediately on return, including terminal batches."""

    @override
    async def execute_tool_calls(
        self,
        tool_calls: list[ToolCallDTO],
        loop_state: ToolLoopState | None = None,
    ) -> list[ToolResultDTO]:
        try:
            tracer = TracerService.get_current_tracer()
        except LookupError:
            tracer = None
        results: list[ToolResultDTO] = []
        for tool_call in tool_calls:
            batch_results = await super().execute_tool_calls([tool_call], loop_state)
            if isinstance(tracer, RecordingTracer):
                _ = tracer.record_tool_results(batch_results, tool_calls=[tool_call])
            results.extend(batch_results)
        return results


def _elapsed_ms(start_time_ns: int | None) -> float:
    if start_time_ns is None:
        return 0.0
    now_ns = time.time_ns()
    return max(0.0, (now_ns - start_time_ns) / 1_000_000.0)


def _summarize_output(output: Any) -> str:
    if isinstance(output, ToolResultDTO):
        return str(output.result if output.success else output.error_message)
    return str(output)
