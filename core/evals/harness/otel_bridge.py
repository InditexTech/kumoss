# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Unified single-trace OpenTelemetry parenting bridge for Langfuse experiments.

In ``LangfuseTracer``, ``trace_chain`` and ``trace_terraform`` start spans with
``context=None``, which in OpenTelemetry inherits ``opentelemetry.context.get_current()``.
Wrapping an entire scenario run (including an optional LLM-as-Judge call) inside
``opentelemetry.trace.use_span(root_span, end_on_exit=False)`` parents every
chain, generation, tool, and Terraform observation under one root span sharing
a single ``trace_id`` that can be linked directly to a Langfuse Dataset Run Item.
"""

from __future__ import annotations

import json
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode
from src.infrastructure.telemetry._initializer import (
    _PROVIDER,  # pyright: ignore[reportPrivateUsage]
    get_tracer,
    shutdown_tracer_provider,
)
from src.infrastructure.telemetry.langfuse_tracer import Attr
from src.shared.config import system_config

from evals.models import ScenarioSpec


@dataclass
class ScenarioTraceHandle:
    """Handle yielded to the runner so it can record output/status and read ``trace_id``."""

    trace_id: str | None
    _span: Span | None = None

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
    metadata: Mapping[str, Any] | None = None,
    enabled: bool = True,
) -> Generator[ScenarioTraceHandle]:
    """Open a root OTel span for a scenario when Langfuse export is enabled."""
    if not enabled:
        yield ScenarioTraceHandle(trace_id=None, _span=None)
        return

    providers = tuple(p.provider for p in scenario.context.providers)
    root_span = get_tracer().start_span(name=f"Eval - {scenario.id}")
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

    trace_id_hex = format(root_span.get_span_context().trace_id, "032x")
    handle = ScenarioTraceHandle(trace_id=trace_id_hex, _span=root_span)
    succeeded = True
    try:
        with trace.use_span(root_span, end_on_exit=False):
            yield handle
    except BaseException as exc:
        succeeded = False
        handle.set_error(str(exc))
        raise
    finally:
        if succeeded:
            root_span.set_status(Status(StatusCode.OK))
        root_span.end()
        _ = _PROVIDER.force_flush()


def flush_and_shutdown_telemetry() -> None:
    """Flush and shut down the shared OTel tracer provider at process exit."""
    shutdown_tracer_provider()
