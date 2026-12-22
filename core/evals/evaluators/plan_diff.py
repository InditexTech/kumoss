# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Terraform plan JSON evaluator using ``deepdiff.DeepDiff``."""

from __future__ import annotations

import fnmatch
from typing import Any, cast, override

from deepdiff import DeepDiff

from evals.evaluators.base import BaseEvaluator, EvaluationArtifacts
from evals.models import EvalScore, PlanResourceChangeAssertion


class PlanDiffEvaluator(BaseEvaluator):
    """Checks ``plan_json['resource_changes']`` actions, counts, and attribute subsets."""

    name: str = "plan_diff"

    @override
    async def evaluate(self, artifacts: EvaluationArtifacts) -> list[EvalScore]:
        assertion = artifacts.scenario.assertions.plan_diff
        if assertion is None:
            return []

        plan_json = artifacts.plan_json
        if plan_json is None:
            return [
                EvalScore(
                    name="plan_json_present",
                    data_type="BOOLEAN",
                    value=0.0,
                    passed=False,
                    comment="No plan_json available for PlanDiffEvaluator",
                    evaluator=self.name,
                )
            ]

        changes: list[dict[str, Any]] = [
            c for c in (plan_json.get("resource_changes") or []) if isinstance(c, dict)
        ]
        scores: list[EvalScore] = []

        if assertion.expected_total_changes is not None:
            count_ok = len(changes) == assertion.expected_total_changes
            scores.append(
                EvalScore(
                    name="plan_total_changes",
                    data_type="NUMERIC",
                    value=float(len(changes)),
                    passed=count_ok,
                    comment=f"changes={len(changes)}, expected={assertion.expected_total_changes}",
                    evaluator=self.name,
                )
            )

        if assertion.forbidden_actions:
            forbidden = set(assertion.forbidden_actions)
            violations: list[str] = []
            for change in changes:
                change_obj = cast(dict[str, Any], change.get("change") or {})
                raw_actions = cast(list[Any], change_obj.get("actions") or [])
                actions = [str(a) for a in raw_actions]
                hit = forbidden.intersection(actions)
                if hit:
                    violations.append(
                        f"{change.get('address', change.get('type'))}:{sorted(hit)}"
                    )
            clean = not violations
            scores.append(
                EvalScore(
                    name="plan_no_forbidden_actions",
                    data_type="BOOLEAN",
                    value=1.0 if clean else 0.0,
                    passed=clean,
                    comment=(
                        "No forbidden plan actions detected"
                        if clean
                        else f"Forbidden actions detected: {violations}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.required_changes:
            missing: list[str] = []
            for req in assertion.required_changes:
                if not _matches_plan_change(changes, req):
                    missing.append(
                        f"{req.address or req.type}(actions={req.actions}, after={req.after_subset})"
                    )
            req_ok = not missing
            scores.append(
                EvalScore(
                    name="plan_required_changes",
                    data_type="BOOLEAN",
                    value=1.0 if req_ok else 0.0,
                    passed=req_ok,
                    comment=(
                        f"Matched all {len(assertion.required_changes)} required plan change(s)"
                        if req_ok
                        else f"Missing required plan changes: {missing}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.expected_plan_subset is not None:
            diff = DeepDiff(
                assertion.expected_plan_subset,
                plan_json,
                ignore_order=True,
                cutoff_distance_for_pairs=1.0,
            )
            # Only mismatches on keys declared in expected_plan_subset matter
            blocking_diff = {
                k: v
                for k, v in diff.items()
                if k
                in {
                    "values_changed",
                    "type_changes",
                    "dictionary_item_removed",
                    "iterable_item_removed",
                }
            }
            subset_ok = not blocking_diff
            scores.append(
                EvalScore(
                    name="plan_subset_match",
                    data_type="BOOLEAN",
                    value=1.0 if subset_ok else 0.0,
                    passed=subset_ok,
                    comment=(
                        "Expected plan JSON subset matched"
                        if subset_ok
                        else f"Plan subset diff: {blocking_diff}"
                    ),
                    evaluator=self.name,
                )
            )

        return scores


def _matches_plan_change(
    changes: list[dict[str, Any]], req: PlanResourceChangeAssertion
) -> bool:
    for item in changes:
        if item.get("type") != req.type:
            continue
        address = str(item.get("address") or "")
        if req.address is not None and not fnmatch.fnmatch(address, req.address):
            continue
        change_obj = cast(dict[str, Any], item.get("change") or {})
        raw_actions = cast(list[Any], change_obj.get("actions") or [])
        actions = [str(a) for a in raw_actions]
        if req.actions and actions != req.actions:
            continue
        if req.after_subset:
            after = change_obj.get("after") or {}
            if not isinstance(after, dict):
                continue
            subset_actual = {k: after.get(k) for k in req.after_subset}
            diff = DeepDiff(req.after_subset, subset_actual, ignore_order=True)
            if diff:
                continue
        return True
    return False
