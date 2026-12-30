# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Deterministic evaluators for all five Tier 1 component targets."""

from __future__ import annotations

import re
from typing import Any, cast, override

from src.domains.dto import (
    ComplianceCheckReport,
    FilteredOperationsDTO,
    TerraformDriftReport,
    TerraformPlanReport,
)
from src.domains.services.compliance_check_service import ComplianceCheckService
from src.domains.value_objects import Conventions

from evals.evaluators.base import BaseEvaluator, EvaluationArtifacts
from evals.models import (
    ComplianceAssertion,
    DriftReconciliationAssertion,
    EvalScore,
    PromptCompositorAssertion,
    ReportGeneratorAssertion,
    RequestsFilterAssertion,
)


class Tier1Evaluator(BaseEvaluator):
    """Evaluates outputs of Tier 1 component scenarios deterministically."""

    name: str = "tier1"

    @override
    async def evaluate(self, artifacts: EvaluationArtifacts) -> list[EvalScore]:
        assertions = artifacts.scenario.assertions
        target = artifacts.scenario.target

        if target == "requests_filter" and assertions.requests_filter is not None:
            return self._eval_requests_filter(
                artifacts.tier1_output, assertions.requests_filter
            )
        if target == "prompt_compositor" and assertions.prompt_compositor is not None:
            return self._eval_prompt_compositor(
                artifacts.tier1_output, assertions.prompt_compositor
            )
        if target == "intent_checker" and assertions.compliance is not None:
            return self._eval_compliance(artifacts.tier1_output, assertions.compliance)
        if (
            target == "drift_reconciliation"
            and assertions.drift_reconciliation is not None
        ):
            return self._eval_drift_reconciliation(
                artifacts.tier1_output, assertions.drift_reconciliation
            )
        if target == "report_generator" and assertions.report_generator is not None:
            return self._eval_report_generator(
                artifacts.tier1_output, assertions.report_generator
            )
        return []

    def _eval_requests_filter(
        self, output: Any, assertion: RequestsFilterAssertion
    ) -> list[EvalScore]:
        if not isinstance(output, dict):
            return [
                EvalScore(
                    name="requests_filter_decision",
                    data_type="BOOLEAN",
                    value=0.0,
                    passed=False,
                    comment=f"Missing requests_filter output (got {type(output).__name__})",
                    evaluator=self.name,
                )
            ]
        out_map = cast(dict[str, Any], output)
        accepted = bool(out_map.get("accepted"))
        explanation = str(out_map.get("explanation") or "")
        decision_ok = accepted == assertion.expected_accepted

        scores = [
            EvalScore(
                name="requests_filter_decision",
                data_type="BOOLEAN",
                value=1.0 if decision_ok else 0.0,
                passed=decision_ok,
                comment=(
                    f"accepted={accepted}, expected={assertion.expected_accepted}"
                    + (f" ({explanation[:160]})" if explanation else "")
                ),
                evaluator=self.name,
            )
        ]

        if assertion.expected_explanation_substrings:
            lower_exp = explanation.lower()
            missing = [
                sub
                for sub in assertion.expected_explanation_substrings
                if sub.lower() not in lower_exp
            ]
            sub_ok = not missing
            scores.append(
                EvalScore(
                    name="requests_filter_explanation",
                    data_type="BOOLEAN",
                    value=1.0 if sub_ok else 0.0,
                    passed=sub_ok,
                    comment=(
                        "All expected explanation substrings present"
                        if sub_ok
                        else f"Missing explanation substrings: {missing}"
                    ),
                    evaluator=self.name,
                )
            )
        return scores

    def _eval_prompt_compositor(
        self, output: Any, assertion: PromptCompositorAssertion
    ) -> list[EvalScore]:
        if not isinstance(output, Conventions):
            return [
                EvalScore(
                    name="compositor_templates_valid",
                    data_type="BOOLEAN",
                    value=0.0,
                    passed=False,
                    comment=f"Expected Conventions, got {type(output).__name__}",
                    evaluator=self.name,
                )
            ]

        actual_templates = set(output.templates)
        expected_templates = set(assertion.must_include_templates)
        optional_templates = set(assertion.optional_templates)
        forbidden_templates = set(assertion.must_exclude_templates)
        actual_abbr = {a.lower() for a in output.abbreviations}
        expected_abbr = {a.lower() for a in assertion.must_include_abbreviations}

        if expected_templates:
            hits = len(actual_templates & expected_templates)
            recall = hits / len(expected_templates)
        else:
            recall = 1.0

        relevant_actual = actual_templates - (optional_templates - expected_templates)
        if relevant_actual:
            if expected_templates:
                precision = len(relevant_actual & expected_templates) / len(
                    relevant_actual
                )
            else:
                precision = 1.0
        else:
            precision = 1.0 if not expected_templates else 0.0

        missing_templates = sorted(expected_templates - actual_templates)
        unexpected_forbidden = sorted(actual_templates & forbidden_templates)
        missing_abbr = sorted(
            a
            for a in expected_abbr
            if not any(
                re.search(rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])", actual)
                is not None
                for actual in actual_abbr
            )
        )

        recall_ok = recall >= assertion.min_recall
        precision_ok = precision >= assertion.min_precision
        excluded_ok = not unexpected_forbidden
        abbr_ok = not missing_abbr

        scores: list[EvalScore] = [
            EvalScore(
                name="compositor_template_recall",
                data_type="NUMERIC",
                value=round(recall, 4),
                passed=recall_ok,
                comment=(
                    f"recall={recall:.2f} (selected={sorted(actual_templates)})"
                    if recall_ok
                    else f"recall={recall:.2f} < {assertion.min_recall:.2f}; missing={missing_templates}"
                ),
                evaluator=self.name,
            ),
            EvalScore(
                name="compositor_template_precision",
                data_type="NUMERIC",
                value=round(precision, 4),
                passed=precision_ok,
                comment=f"precision={precision:.2f} (min={assertion.min_precision:.2f})",
                evaluator=self.name,
            ),
        ]

        if forbidden_templates:
            scores.append(
                EvalScore(
                    name="compositor_no_forbidden_templates",
                    data_type="BOOLEAN",
                    value=1.0 if excluded_ok else 0.0,
                    passed=excluded_ok,
                    comment=(
                        "No forbidden templates selected"
                        if excluded_ok
                        else f"Forbidden templates selected: {unexpected_forbidden}"
                    ),
                    evaluator=self.name,
                )
            )

        if expected_abbr:
            scores.append(
                EvalScore(
                    name="compositor_abbreviations",
                    data_type="BOOLEAN",
                    value=1.0 if abbr_ok else 0.0,
                    passed=abbr_ok,
                    comment=(
                        f"Matched abbreviations ({sorted(actual_abbr)})"
                        if abbr_ok
                        else f"Missing abbreviations: {missing_abbr} (got {sorted(actual_abbr)})"
                    ),
                    evaluator=self.name,
                )
            )
        return scores

    def _eval_compliance(
        self, output: Any, assertion: ComplianceAssertion
    ) -> list[EvalScore]:
        if not isinstance(output, ComplianceCheckReport):
            return [
                EvalScore(
                    name="compliance_verdict",
                    data_type="BOOLEAN",
                    value=0.0,
                    passed=False,
                    comment=f"Expected ComplianceCheckReport, got {type(output).__name__}",
                    evaluator=self.name,
                )
            ]

        flagged_rules = {v.rule_id for v in output.violations}
        sources = {v.source for v in output.violations}
        verdict_ok = output.passed == assertion.expected_passed
        policy_unavail = (
            ComplianceCheckService.POLICY_UNAVAILABLE_RULE in flagged_rules
            and not assertion.allow_policy_unavailable
        )

        scores: list[EvalScore] = [
            EvalScore(
                name="compliance_verdict",
                data_type="BOOLEAN",
                value=1.0 if verdict_ok else 0.0,
                passed=verdict_ok,
                comment=(
                    f"passed={output.passed}, expected={assertion.expected_passed}, "
                    + f"rules={sorted(flagged_rules)}"
                ),
                evaluator=self.name,
            ),
            EvalScore(
                name="compliance_policy_available",
                data_type="BOOLEAN",
                value=0.0 if policy_unavail else 1.0,
                passed=not policy_unavail,
                comment=(
                    "Policy engine evaluated cleanly"
                    if not policy_unavail
                    else "Unexpected policy_unavailable violation"
                ),
                evaluator=self.name,
            ),
        ]

        if assertion.must_flag_rules:
            missing_rules = [
                r for r in assertion.must_flag_rules if r not in flagged_rules
            ]
            rules_ok = not missing_rules
            scores.append(
                EvalScore(
                    name="compliance_expected_rules",
                    data_type="BOOLEAN",
                    value=1.0 if rules_ok else 0.0,
                    passed=rules_ok,
                    comment=(
                        f"Flagged expected rules {assertion.must_flag_rules}"
                        if rules_ok
                        else f"Missing expected rules {missing_rules}; actual={sorted(flagged_rules)}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.must_not_flag_rules:
            unwanted = [r for r in assertion.must_not_flag_rules if r in flagged_rules]
            clean = not unwanted
            scores.append(
                EvalScore(
                    name="compliance_no_false_positives",
                    data_type="BOOLEAN",
                    value=1.0 if clean else 0.0,
                    passed=clean,
                    comment=(
                        "No forbidden rules flagged"
                        if clean
                        else f"Unexpected rules flagged: {unwanted}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.expected_sources:
            missing_sources = [
                s for s in assertion.expected_sources if s not in sources
            ]
            src_ok = not missing_sources
            scores.append(
                EvalScore(
                    name="compliance_violation_sources",
                    data_type="BOOLEAN",
                    value=1.0 if src_ok else 0.0,
                    passed=src_ok,
                    comment=(
                        f"Matched expected sources {assertion.expected_sources}"
                        if src_ok
                        else f"Missing sources {missing_sources}; actual={sorted(sources)}"
                    ),
                    evaluator=self.name,
                )
            )
        return scores

    def _eval_drift_reconciliation(
        self, output: Any, assertion: DriftReconciliationAssertion
    ) -> list[EvalScore]:
        kept_ops: list[str]
        excluded_ops: list[str] = []

        if isinstance(output, FilteredOperationsDTO):
            kept_ops = [op for group in output.kept for op in group]
            excluded_ops = list(output.excluded)
        elif isinstance(output, list):
            kept_ops = [
                op
                for group in output
                for op in (group if isinstance(group, list) else [group])
                if isinstance(op, str)
            ]
        elif isinstance(output, dict):
            out_map = cast(dict[str, Any], output)
            raw_kept = cast(list[Any], out_map.get("kept") or [])
            kept_ops = [
                op
                for group in raw_kept
                for op in (group if isinstance(group, list) else [group])
                if isinstance(op, str)
            ]
            excluded_ops = [
                str(x) for x in cast(list[Any], out_map.get("excluded") or [])
            ]
        else:
            return [
                EvalScore(
                    name="drift_reconciliation_valid",
                    data_type="BOOLEAN",
                    value=0.0,
                    passed=False,
                    comment=f"Unexpected drift output type {type(output).__name__}",
                    evaluator=self.name,
                )
            ]

        joined_kept = "\n".join(kept_ops).lower()
        count_ok = True
        count_reasons: list[str] = []
        if (
            assertion.expected_kept_count is not None
            and len(kept_ops) != assertion.expected_kept_count
        ):
            count_ok = False
            count_reasons.append(
                f"kept={len(kept_ops)} != expected {assertion.expected_kept_count}"
            )
        if (
            assertion.min_kept_count is not None
            and len(kept_ops) < assertion.min_kept_count
        ):
            count_ok = False
            count_reasons.append(
                f"kept={len(kept_ops)} < min {assertion.min_kept_count}"
            )
        if (
            assertion.max_kept_count is not None
            and len(kept_ops) > assertion.max_kept_count
        ):
            count_ok = False
            count_reasons.append(
                f"kept={len(kept_ops)} > max {assertion.max_kept_count}"
            )

        scores: list[EvalScore] = [
            EvalScore(
                name="drift_kept_count",
                data_type="NUMERIC",
                value=float(len(kept_ops)),
                passed=count_ok,
                comment="; ".join(count_reasons)
                if count_reasons
                else f"kept={len(kept_ops)}",
                evaluator=self.name,
            )
        ]

        if assertion.must_keep_substrings:
            missing = [
                sub
                for sub in assertion.must_keep_substrings
                if sub.lower() not in joined_kept
            ]
            keep_ok = not missing
            scores.append(
                EvalScore(
                    name="drift_kept_substrings",
                    data_type="BOOLEAN",
                    value=1.0 if keep_ok else 0.0,
                    passed=keep_ok,
                    comment=(
                        "All required drift substrings retained"
                        if keep_ok
                        else f"Missing kept substrings: {missing}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.must_remove_substrings:
            leaked = [
                sub
                for sub in assertion.must_remove_substrings
                if sub.lower() in joined_kept
            ]
            remove_ok = not leaked
            scores.append(
                EvalScore(
                    name="drift_removed_substrings",
                    data_type="BOOLEAN",
                    value=1.0 if remove_ok else 0.0,
                    passed=remove_ok,
                    comment=(
                        "All forbidden substrings removed"
                        if remove_ok
                        else f"Forbidden substrings still present: {leaked}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.min_excluded_count is not None:
            excl_ok = len(excluded_ops) >= assertion.min_excluded_count
            scores.append(
                EvalScore(
                    name="drift_excluded_count",
                    data_type="NUMERIC",
                    value=float(len(excluded_ops)),
                    passed=excl_ok,
                    comment=f"excluded={len(excluded_ops)} (min={assertion.min_excluded_count})",
                    evaluator=self.name,
                )
            )

        return scores

    def _eval_report_generator(
        self, output: Any, assertion: ReportGeneratorAssertion
    ) -> list[EvalScore]:
        scores: list[EvalScore] = []
        if isinstance(output, TerraformPlanReport):
            mismatches: list[str] = []
            for field_name, expected in (
                ("create", assertion.expected_create),
                ("update", assertion.expected_update),
                ("delete", assertion.expected_delete),
                ("recreate", assertion.expected_recreate),
            ):
                if expected is not None:
                    actual = getattr(output.summary, field_name)
                    if actual != expected:
                        mismatches.append(f"{field_name}={actual} != {expected}")
            counts_ok = not mismatches
            scores.append(
                EvalScore(
                    name="report_summary_counts",
                    data_type="BOOLEAN",
                    value=1.0 if counts_ok else 0.0,
                    passed=counts_ok,
                    comment=(
                        f"Summary counts matched ({output.summary.model_dump()})"
                        if counts_ok
                        else "; ".join(mismatches)
                    ),
                    evaluator=self.name,
                )
            )
            if assertion.expected_impact_level is not None:
                actual_level = output.potential_impact.banner.level
                level_ok = actual_level == assertion.expected_impact_level
                scores.append(
                    EvalScore(
                        name="report_impact_level",
                        data_type="BOOLEAN",
                        value=1.0 if level_ok else 0.0,
                        passed=level_ok,
                        comment=f"impact_level={actual_level}, expected={assertion.expected_impact_level}",
                        evaluator=self.name,
                    )
                )
            return scores

        if isinstance(output, TerraformDriftReport):
            if assertion.expected_drift_status is not None:
                status_ok = output.status == assertion.expected_drift_status
                scores.append(
                    EvalScore(
                        name="report_drift_status",
                        data_type="BOOLEAN",
                        value=1.0 if status_ok else 0.0,
                        passed=status_ok,
                        comment=f"status={output.status}, expected={assertion.expected_drift_status}",
                        evaluator=self.name,
                    )
                )
            if assertion.min_remediated_resources is not None:
                rem_ok = (
                    len(output.remediated_resources)
                    >= assertion.min_remediated_resources
                )
                scores.append(
                    EvalScore(
                        name="report_remediated_resources",
                        data_type="NUMERIC",
                        value=float(len(output.remediated_resources)),
                        passed=rem_ok,
                        comment=(
                            f"remediated={len(output.remediated_resources)} "
                            + f"(min={assertion.min_remediated_resources})"
                        ),
                        evaluator=self.name,
                    )
                )
            if assertion.min_whitelisted_exceptions is not None:
                exc_ok = (
                    len(output.whitelisted_exceptions)
                    >= assertion.min_whitelisted_exceptions
                )
                scores.append(
                    EvalScore(
                        name="report_whitelisted_exceptions",
                        data_type="NUMERIC",
                        value=float(len(output.whitelisted_exceptions)),
                        passed=exc_ok,
                        comment=(
                            f"whitelisted={len(output.whitelisted_exceptions)} "
                            + f"(min={assertion.min_whitelisted_exceptions})"
                        ),
                        evaluator=self.name,
                    )
                )
            if assertion.must_mention_exception_substrings:
                haystack = " ".join(
                    f"{e.resource_address} {e.change} {e.rule}"
                    for e in output.whitelisted_exceptions
                ).lower()
                missing = [
                    s
                    for s in assertion.must_mention_exception_substrings
                    if s.lower() not in haystack
                ]
                sub_ok = not missing
                scores.append(
                    EvalScore(
                        name="report_exception_details",
                        data_type="BOOLEAN",
                        value=1.0 if sub_ok else 0.0,
                        passed=sub_ok,
                        comment=(
                            "Whitelisted exception details matched"
                            if sub_ok
                            else f"Missing exception substrings: {missing}"
                        ),
                        evaluator=self.name,
                    )
                )
            return scores

        return [
            EvalScore(
                name="report_schema_valid",
                data_type="BOOLEAN",
                value=0.0,
                passed=False,
                comment=f"Unsupported or missing report output: {type(output).__name__}",
                evaluator=self.name,
            )
        ]
