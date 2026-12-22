# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Real OPA policy evaluator and CRUD compliance outcome evaluator."""

from __future__ import annotations

from typing import override

from src.domains.dto import ComplianceCheckReport
from src.domains.exceptions import PolicyEvaluationError
from src.infrastructure.policy import OpaPolicyEngine

from evals.evaluators.base import BaseEvaluator, EvaluationArtifacts
from evals.models import EvalScore


class OpaPolicyEvaluator(BaseEvaluator):
    """Evaluates ``plan_json`` through the production ``OpaPolicyEngine``."""

    name: str = "opa_policy"

    def __init__(self, policy_engine: OpaPolicyEngine | None = None) -> None:
        self._engine: OpaPolicyEngine = policy_engine or OpaPolicyEngine()

    @override
    async def evaluate(self, artifacts: EvaluationArtifacts) -> list[EvalScore]:
        assertion = artifacts.scenario.assertions.opa
        if assertion is None:
            return []

        if artifacts.plan_json is None:
            return [
                EvalScore(
                    name="opa_policy_passed",
                    data_type="BOOLEAN",
                    value=0.0,
                    passed=False,
                    comment="No plan_json available to evaluate with OPA",
                    evaluator=self.name,
                )
            ]

        providers = [p.provider for p in artifacts.scenario.context.providers]
        try:
            decision = await self._engine.evaluate(artifacts.plan_json, providers)
        except PolicyEvaluationError as exc:
            return [
                EvalScore(
                    name="opa_policy_passed",
                    data_type="BOOLEAN",
                    value=0.0,
                    passed=False,
                    comment=f"OPA evaluation failed: {exc.message}",
                    evaluator=self.name,
                )
            ]

        blocking = [v for v in decision.violations if v.blocking]
        actual_passed = not blocking
        flagged_rules = {v.rule_id for v in decision.violations}
        verdict_ok = actual_passed == assertion.expected_passed

        scores: list[EvalScore] = [
            EvalScore(
                name="opa_policy_passed",
                data_type="BOOLEAN",
                value=1.0 if actual_passed else 0.0,
                passed=verdict_ok,
                comment=(
                    f"opa_passed={actual_passed}, expected={assertion.expected_passed}, "
                    + f"rules={sorted(flagged_rules)}"
                ),
                evaluator=self.name,
            )
        ]

        if assertion.must_flag_rules:
            missing = [r for r in assertion.must_flag_rules if r not in flagged_rules]
            ok = not missing
            scores.append(
                EvalScore(
                    name="opa_expected_rules",
                    data_type="BOOLEAN",
                    value=1.0 if ok else 0.0,
                    passed=ok,
                    comment=(
                        f"Flagged expected OPA rules {assertion.must_flag_rules}"
                        if ok
                        else f"Missing OPA rules {missing}; actual={sorted(flagged_rules)}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.must_not_flag_rules:
            unwanted = [r for r in assertion.must_not_flag_rules if r in flagged_rules]
            ok = not unwanted
            scores.append(
                EvalScore(
                    name="opa_no_unexpected_rules",
                    data_type="BOOLEAN",
                    value=1.0 if ok else 0.0,
                    passed=ok,
                    comment=(
                        "No forbidden OPA rules triggered"
                        if ok
                        else f"Unexpected OPA rules triggered: {unwanted}"
                    ),
                    evaluator=self.name,
                )
            )

        return scores


class CrudOutcomeEvaluator(BaseEvaluator):
    """Validates Tier 2 ``TerraformCRUDHandler`` lock & compliance outcomes."""

    name: str = "crud_outcome"

    @override
    async def evaluate(self, artifacts: EvaluationArtifacts) -> list[EvalScore]:
        assertion = artifacts.scenario.assertions.crud
        if assertion is None:
            return []

        scores: list[EvalScore] = []
        if assertion.expected_blocked is not None:
            actual_blocked = artifacts.crud_blocked
            ok = actual_blocked is assertion.expected_blocked
            scores.append(
                EvalScore(
                    name="crud_session_blocked",
                    data_type="BOOLEAN",
                    value=1.0 if ok else 0.0,
                    passed=ok,
                    comment=f"is_blocked={actual_blocked}, expected={assertion.expected_blocked}",
                    evaluator=self.name,
                )
            )

        report = artifacts.compliance_report
        if assertion.expected_compliance_passed is not None:
            actual_passed = (
                report.passed if isinstance(report, ComplianceCheckReport) else None
            )
            ok = actual_passed is assertion.expected_compliance_passed
            scores.append(
                EvalScore(
                    name="crud_compliance_passed",
                    data_type="BOOLEAN",
                    value=1.0 if ok else 0.0,
                    passed=ok,
                    comment=(
                        f"compliance.passed={actual_passed}, "
                        + f"expected={assertion.expected_compliance_passed}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.must_flag_compliance_rules:
            flagged: set[str] = (
                {v.rule_id for v in report.violations}
                if isinstance(report, ComplianceCheckReport)
                else set()
            )
            missing = [
                r for r in assertion.must_flag_compliance_rules if r not in flagged
            ]
            ok = not missing
            scores.append(
                EvalScore(
                    name="crud_compliance_rules",
                    data_type="BOOLEAN",
                    value=1.0 if ok else 0.0,
                    passed=ok,
                    comment=(
                        f"Flagged rules {assertion.must_flag_compliance_rules}"
                        if ok
                        else f"Missing compliance rules {missing}; actual={sorted(flagged)}"
                    ),
                    evaluator=self.name,
                )
            )

        return scores
