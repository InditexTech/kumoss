# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Unified Langfuse v4 OpenTelemetry experiment bridge.

In Langfuse v4, experiments and dataset runs are ingested natively over OTLP
using the ``x-langfuse-ingestion-version: 4`` header and ``langfuse.experiment.*``
attributes propagated via OpenTelemetry Baggage onto every scenario root span
and its child spans (``Chain - *``, ``Async Inference``, ``Tool call - *``,
``Terraform *``, and judge spans).

To avoid modifying ``core/src/``, this module creates an eval-dedicated
``TracerProvider`` equipped with ``ExperimentBaggageSpanProcessor`` and
temporarily routes ``LangfuseTracer`` through it during evaluation runs.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Final, cast, final, override
from unittest.mock import patch

from opentelemetry import baggage, trace
from opentelemetry import context as otel_context
from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import (
    ReadableSpan,
    SpanLimits,
    SpanProcessor,
    TracerProvider,
)
from opentelemetry.sdk.trace import (
    Span as SdkSpan,
)
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.trace import Span, SpanContext, Status, StatusCode, Tracer
from opentelemetry.util import types as otel_types
from src.infrastructure.telemetry import langfuse_tracer as _langfuse_tracer_mod
from src.infrastructure.telemetry.langfuse_tracer import Attr
from src.shared.config import system_config

from evals.models import ScenarioSpec

_EVAL_TRACER_NAME = "kumoss-eval"
_EXPERIMENT_BAGGAGE_PREFIX = "langfuse.experiment."
_EVAL_TRACE_TAGS_BAGGAGE_KEY = "eval.trace_tags"
_EVAL_IS_JUDGE_BAGGAGE_KEY = "eval.is_judge"


@final
class ExperimentAttr:
    """Langfuse v4 OpenTelemetry span and baggage attribute names for experiments."""

    ID: Final[str] = "langfuse.experiment.id"
    NAME: Final[str] = "langfuse.experiment.name"
    DESCRIPTION: Final[str] = "langfuse.experiment.description"
    DATASET_ID: Final[str] = "langfuse.experiment.dataset.id"
    METADATA: Final[str] = "langfuse.experiment.metadata"
    ITEM_ID: Final[str] = "langfuse.experiment.item.id"
    ITEM_ROOT_OBSERVATION_ID: Final[str] = (
        "langfuse.experiment.item.root_observation_id"
    )
    ITEM_EXPECTED_OUTPUT: Final[str] = "langfuse.experiment.item.expected_output"
    ITEM_METADATA: Final[str] = "langfuse.experiment.item.metadata"


class ExperimentBaggageSpanProcessor(SpanProcessor):
    """Copies ``langfuse.experiment.*`` OpenTelemetry Baggage entries onto every span."""

    @override
    def on_start(
        self,
        span: SdkSpan,
        parent_context: Context | None = None,
    ) -> None:
        ctx = (
            parent_context if parent_context is not None else otel_context.get_current()
        )
        for key, value in baggage.get_all(ctx).items():
            if key.startswith(_EXPERIMENT_BAGGAGE_PREFIX) and value is not None:
                span.set_attribute(key, str(value))

    @override
    def on_end(self, span: ReadableSpan) -> None:
        _ = span

    @override
    def shutdown(self) -> None:
        pass

    @override
    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        _ = timeout_millis
        return True


def _v4_otlp_headers() -> dict[str, str]:
    telemetry = system_config.telemetry
    credentials = f"{telemetry.public_key}:{telemetry.secret_key}"
    token = base64.b64encode(credentials.encode()).decode()
    return {
        "Authorization": f"Basic {token}",
        "x-langfuse-ingestion-version": "4",
    }


def build_eval_tracer_provider(
    extra_processors: list[SpanProcessor] | None = None,
    *,
    export_otlp: bool = True,
) -> TracerProvider:
    """Create an eval-dedicated OTel ``TracerProvider`` targeting Langfuse v4 OTLP."""
    telemetry = system_config.telemetry
    provider = TracerProvider(
        resource=Resource(attributes={SERVICE_NAME: "kumoss-eval"}),
        span_limits=SpanLimits(max_attributes=telemetry.otel_attribute_count_limit),
    )
    provider.add_span_processor(ExperimentBaggageSpanProcessor())
    if extra_processors:
        for processor in extra_processors:
            provider.add_span_processor(processor)
    if export_otlp:
        if telemetry.otel_console_exporter:
            provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        provider.add_span_processor(
            BatchSpanProcessor(
                span_exporter=OTLPSpanExporter(
                    endpoint=f"{telemetry.langfuse_url}api/public/otel/v1/traces",
                    headers=_v4_otlp_headers(),
                )
            )
        )
    return provider


@dataclass
class _TelemetryState:
    eval_provider: TracerProvider | None = None
    active_provider: TracerProvider | None = None


_state = _TelemetryState()


def _get_or_create_eval_provider() -> TracerProvider:
    if _state.eval_provider is None:
        _state.eval_provider = build_eval_tracer_provider()
    return _state.eval_provider


def get_eval_tracer() -> Tracer:
    """Return the active eval OTel tracer (falling back to the default v4 eval provider)."""
    provider = _state.active_provider or _get_or_create_eval_provider()
    return provider.get_tracer(_EVAL_TRACER_NAME)


@final
class _EvalSpanWrapper(Span):
    """Forwarding ``Span`` subclass preserving eval tags, judge metadata, and OTel parentage."""

    def __init__(self, span: Span, *, is_judge: bool, eval_tags: tuple[str, ...]) -> None:
        self._span: Span = span
        self._is_judge: bool = is_judge
        self._eval_tags: tuple[str, ...] = eval_tags

    @override
    def end(self, end_time: int | None = None) -> None:
        self._span.end(end_time=end_time)

    @override
    def get_span_context(self) -> SpanContext:
        return self._span.get_span_context()

    @override
    def set_attributes(self, attributes: Mapping[str, otel_types.AnyValue]) -> None:
        for key, value in attributes.items():
            self.set_attribute(key, value)

    @override
    def set_attribute(self, key: str, value: otel_types.AnyValue) -> None:
        if key == Attr.TRACE_TAGS and self._eval_tags:
            extra = (
                tuple(str(cast(object, t)) for t in cast(list[Any] | tuple[Any, ...], value))
                if isinstance(value, (list, tuple))
                else (str(cast(object, value)),)
            )
            merged = tuple(dict.fromkeys((*self._eval_tags, *extra)))
            self._span.set_attribute(key, merged)
            return
        if (
            self._is_judge
            and key == f"{Attr.METADATA}.chain_type"
            and value == "IAC_GENERATOR"
        ):
            self._span.set_attribute(key, "LLM_JUDGE")
            return
        self._span.set_attribute(key, value)

    @override
    def add_event(
        self,
        name: str,
        attributes: otel_types.Attributes = None,
        timestamp: int | None = None,
    ) -> None:
        self._span.add_event(name, attributes=attributes, timestamp=timestamp)

    @override
    def add_link(
        self,
        context: SpanContext,
        attributes: otel_types.Attributes = None,
    ) -> None:
        self._span.add_link(context, attributes=attributes)

    @override
    def update_name(self, name: str) -> None:
        self._span.update_name(name)

    @override
    def is_recording(self) -> bool:
        return self._span.is_recording()

    @override
    def set_status(
        self,
        status: Status | StatusCode,
        description: str | None = None,
    ) -> None:
        self._span.set_status(status, description=description)

    @override
    def record_exception(
        self,
        exception: BaseException,
        attributes: otel_types.Attributes = None,
        timestamp: int | None = None,
        escaped: bool = False,
    ) -> None:
        self._span.record_exception(
            exception,
            attributes=attributes,
            timestamp=timestamp,
            escaped=escaped,
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self._span, name)


@final
class _EvalTracerWrapper:
    """Wraps the eval OTel Tracer to rewrite judge spans and preserve eval trace tags."""

    def __init__(self, tracer: Tracer) -> None:
        self._tracer: Tracer = tracer

    def start_span(
        self,
        name: str,
        context: Context | None = None,
        *args: Any,
        **kwargs: Any,
    ) -> Span:
        ctx = context if context is not None else otel_context.get_current()
        is_judge = baggage.get_baggage(_EVAL_IS_JUDGE_BAGGAGE_KEY, context=ctx) == "true"
        raw_tags = baggage.get_baggage(_EVAL_TRACE_TAGS_BAGGAGE_KEY, context=ctx)
        eval_tags: tuple[str, ...] = ()
        if isinstance(raw_tags, str) and raw_tags:
            try:
                parsed = json.loads(raw_tags)
                if isinstance(parsed, list):
                    eval_tags = tuple(
                        str(cast(object, t)) for t in cast(list[Any], parsed)
                    )
            except ValueError:
                pass
        effective_name = (
            "Chain - LLM_JUDGE" if is_judge and name == "Chain - IAC_GENERATOR" else name
        )
        span = self._tracer.start_span(effective_name, context=context, *args, **kwargs)
        return _EvalSpanWrapper(span, is_judge=is_judge, eval_tags=eval_tags)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._tracer, name)


@contextmanager
def eval_judge_context() -> Generator[None]:
    """Mark child spans created inside this block as ``LLM_JUDGE`` spans."""
    ctx = baggage.set_baggage(
        _EVAL_IS_JUDGE_BAGGAGE_KEY, "true", context=otel_context.get_current()
    )
    token = otel_context.attach(ctx)
    try:
        yield
    finally:
        otel_context.detach(token)


@contextmanager
def eval_telemetry_provider(
    *,
    enabled: bool = True,
    provider: TracerProvider | None = None,
) -> Generator[TracerProvider | None]:
    """Route ``LangfuseTracer`` and scenario root spans through the Langfuse v4 eval provider."""
    if not enabled:
        yield None
        return

    resolved = provider or _get_or_create_eval_provider()
    previous = _state.active_provider
    _state.active_provider = resolved

    def _tracer_factory() -> Tracer:
        return cast(
            Tracer,
            cast(object, _EvalTracerWrapper(resolved.get_tracer(_EVAL_TRACER_NAME))),
        )

    with patch.object(_langfuse_tracer_mod, "get_tracer", side_effect=_tracer_factory):
        try:
            yield resolved
        finally:
            _ = resolved.force_flush()
            _state.active_provider = previous


@dataclass
class ScenarioTraceHandle:
    """Handle yielded to the runner so it can record output/status and read IDs."""

    trace_id: str | None
    span_id: str | None = None
    experiment_id: str | None = None
    _span: Span | None = None
    has_error: bool = False

    def set_output(self, payload: Any) -> None:
        if self._span is None:
            return
        serialized = (
            payload
            if isinstance(payload, str)
            else json.dumps(payload, ensure_ascii=False, default=str)
        )
        self._span.set_attribute(Attr.OUTPUT, serialized)

    def set_error(self, message: str) -> None:
        self.has_error = True
        if self._span is None:
            return
        self._span.set_attribute(Attr.LEVEL, "ERROR")
        self._span.set_attribute(Attr.STATUS_MESSAGE, message)
        self._span.set_status(Status(StatusCode.ERROR, message))


@contextmanager
def scenario_trace_context(
    scenario: ScenarioSpec,
    *,
    session_id: str,
    run_name: str,
    experiment_id: str | None = None,
    experiment_name: str | None = None,
    experiment_description: str | None = None,
    dataset_id: str | None = None,
    metadata: Mapping[str, Any] | None = None,
    enabled: bool = True,
) -> Generator[ScenarioTraceHandle]:
    """Open a Langfuse v4 experiment item root span and propagate Baggage to child spans."""
    if not enabled:
        yield ScenarioTraceHandle(trace_id=None, span_id=None, experiment_id=None)
        return

    exp_id = experiment_id or f"{run_name}:{scenario.dataset_name()}"
    exp_name = experiment_name or f"{run_name} ({scenario.tier}/{scenario.target})"
    providers = tuple(p.provider for p in scenario.context.providers)

    eval_tags = ("eval", scenario.tier, scenario.target, *providers)
    exp_baggage: dict[str, str] = {
        ExperimentAttr.ID: exp_id,
        ExperimentAttr.NAME: exp_name,
        ExperimentAttr.ITEM_ID: scenario.dataset_item_id(),
        _EVAL_TRACE_TAGS_BAGGAGE_KEY: json.dumps(list(eval_tags)),
    }
    if dataset_id:
        exp_baggage[ExperimentAttr.DATASET_ID] = dataset_id
    if metadata:
        for key, value in metadata.items():
            if value is not None:
                exp_baggage[f"{ExperimentAttr.METADATA}.{key}"] = (
                    value
                    if isinstance(value, str)
                    else json.dumps(value, ensure_ascii=False, default=str)
                )

    ctx_with_exp = otel_context.get_current()
    for b_key, b_val in exp_baggage.items():
        ctx_with_exp = baggage.set_baggage(b_key, b_val, context=ctx_with_exp)
    exp_token = otel_context.attach(ctx_with_exp)

    provider = _state.active_provider or _get_or_create_eval_provider()
    root_span = provider.get_tracer(_EVAL_TRACER_NAME).start_span(
        name=f"Eval - {scenario.id}"
    )

    span_ctx = root_span.get_span_context()
    trace_id_hex = format(span_ctx.trace_id, "032x")
    span_id_hex = format(span_ctx.span_id, "016x")

    root_span.set_attribute(ExperimentAttr.ITEM_ROOT_OBSERVATION_ID, span_id_hex)
    if experiment_description:
        root_span.set_attribute(ExperimentAttr.DESCRIPTION, experiment_description)
    root_span.set_attribute(
        ExperimentAttr.ITEM_EXPECTED_OUTPUT,
        json.dumps(scenario.dataset_expected_output(), ensure_ascii=False, default=str),
    )

    item_meta: dict[str, Any] = {
        "scenario_id": scenario.id,
        "tier": scenario.tier,
        "target": scenario.target,
        "tags": scenario.tags,
    }
    for key, value in item_meta.items():
        root_span.set_attribute(
            f"{ExperimentAttr.ITEM_METADATA}.{key}",
            value
            if isinstance(value, str)
            else json.dumps(value, ensure_ascii=False, default=str),
        )

    root_span.set_attribute(Attr.SESSION_ID, session_id)
    root_span.set_attribute(Attr.USER_ID, "kumoss-eval")
    root_span.set_attribute(Attr.ENVIRONMENT, system_config.environment)
    root_span.set_attribute(
        Attr.TRACE_TAGS, ("eval", scenario.tier, scenario.target, *providers)
    )
    root_span.set_attribute(
        Attr.INPUT,
        json.dumps(scenario.dataset_input_payload(), ensure_ascii=False, default=str),
    )

    trace_meta: dict[str, Any] = {
        "scenario_id": scenario.id,
        "tier": scenario.tier,
        "target": scenario.target,
        "run_name": run_name,
        "experiment_id": exp_id,
        **(dict(metadata) if metadata else {}),
    }
    for key, value in trace_meta.items():
        if value is not None:
            root_span.set_attribute(
                f"{Attr.TRACE_METADATA}.{key}",
                value
                if isinstance(value, str)
                else json.dumps(value, ensure_ascii=False, default=str),
            )

    ctx_with_root = baggage.set_baggage(
        ExperimentAttr.ITEM_ROOT_OBSERVATION_ID,
        span_id_hex,
        context=otel_context.get_current(),
    )
    root_baggage_token = otel_context.attach(ctx_with_root)

    handle = ScenarioTraceHandle(
        trace_id=trace_id_hex,
        span_id=span_id_hex,
        experiment_id=exp_id,
        _span=root_span,
    )
    succeeded = True
    try:
        with trace.use_span(root_span, end_on_exit=False):
            yield handle
    except BaseException as exc:
        succeeded = False
        handle.set_error(str(exc))
        raise
    finally:
        otel_context.detach(root_baggage_token)
        otel_context.detach(exp_token)
        if succeeded and not handle.has_error:
            root_span.set_status(Status(StatusCode.OK))
        root_span.end()


def flush_and_shutdown_telemetry() -> None:
    """Flush and shut down the eval OTel tracer provider at process exit."""
    if _state.eval_provider is not None:
        _state.eval_provider.shutdown()
        _state.eval_provider = None
