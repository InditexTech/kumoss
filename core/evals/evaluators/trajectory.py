# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Trajectory and convergence evaluator over RecordingTracer metrics."""

from __future__ import annotations

from typing import override

from evals.evaluators.base import BaseEvaluator, EvaluationArtifacts
from evals.models import EvalScore, TrajectoryThresholds


class TrajectoryEvaluator(BaseEvaluator):
    """Emits telemetry metrics and enforces convergence / budget thresholds."""

    name: str = "trajectory"

    @override
    async def evaluate(self, artifacts: EvaluationArtifacts) -> list[EvalScore]:
        t = artifacts.trajectory
        limits = artifacts.scenario.assertions.trajectory or TrajectoryThresholds(
            must_converge=True
        )

        scores: list[EvalScore] = [
            EvalScore(
                name="converged",
                data_type="BOOLEAN",
                value=1.0 if t.converged else 0.0,
                passed=(t.converged if limits.must_converge else True),
                comment=(
                    "Converged cleanly"
                    if t.converged
                    else f"Did not converge: {artifacts.error or 'validation failed'}"
                ),
                evaluator=self.name,
            ),
            _numeric_threshold(
                "validation_iterations",
                float(t.validation_iterations),
                limits.max_validation_iterations,
                self.name,
            ),
            _numeric_threshold(
                "llm_turns",
                float(t.llm_turns),
                limits.max_llm_turns,
                self.name,
            ),
            _numeric_threshold(
                "tool_calls_total",
                float(t.tool_calls_total),
                limits.max_tool_calls,
                self.name,
            ),
            _numeric_threshold(
                "tool_errors",
                float(t.tool_errors),
                limits.max_tool_errors,
                self.name,
            ),
            _numeric_threshold(
                "duplicate_tool_calls",
                float(t.duplicate_tool_calls),
                limits.max_duplicate_tool_calls,
                self.name,
            ),
            _numeric_threshold(
                "nudges_triggered",
                float(t.nudges_triggered),
                limits.max_nudges,
                self.name,
            ),
            _numeric_threshold(
                "total_tokens",
                float(t.total_tokens),
                limits.max_total_tokens,
                self.name,
            ),
            _numeric_threshold(
                "latency_ms",
                float(t.latency_ms),
                limits.max_latency_ms,
                self.name,
            ),
        ]
        return scores


def _numeric_threshold(
    name: str,
    actual: float,
    limit: float | None,
    evaluator: str,
) -> EvalScore:
    passed = limit is None or actual <= float(limit)
    comment = (
        f"{actual:g} <= {limit:g}"
        if limit is not None and passed
        else (
            f"{actual:g} exceeded max {limit:g}" if limit is not None else f"{actual:g}"
        )
    )
    return EvalScore(
        name=name,
        data_type="NUMERIC",
        value=actual,
        passed=passed,
        comment=comment,
        evaluator=evaluator,
    )
