# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Base evaluator abstractions and shared artifact container."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evals.harness.recording_tracer import ToolCallRecord
from evals.models import EvalScore, ScenarioSpec, TrajectorySummary


@dataclass
class EvaluationArtifacts:
    """All outputs collected from running one scenario, passed to every evaluator."""

    scenario: ScenarioSpec
    trajectory: TrajectorySummary
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    repo_dir: Path | None = None
    git_diff: str = ""
    plan_text: str = ""
    plan_json: dict[str, Any] | None = None
    tier1_output: Any = None
    crud_blocked: bool | None = None
    compliance_report: Any = None
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class BaseEvaluator(ABC):
    """Contract implemented by all deterministic and LLM-based evaluators."""

    name: str = "base"

    @abstractmethod
    async def evaluate(self, artifacts: EvaluationArtifacts) -> list[EvalScore]:
        """Compute typed scores for ``artifacts``."""
