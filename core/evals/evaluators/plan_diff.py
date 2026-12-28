# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Terraform plan JSON evaluator using ``deepdiff.DeepDiff``."""

from __future__ import annotations

import fnmatch
from typing import Any, cast, override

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
        effective_changes = [c for c in changes if _extract_actions(c) != ["no-op"]]
        scores: list[EvalScore] = []

        if assertion.expected_total_changes is not None:
            count_ok = len(effective_changes) == assertion.expected_total_changes
            scores.append(
                EvalScore(
                    name="plan_total_changes",
                    data_type="NUMERIC",
                    value=float(len(effective_changes)),
                    passed=count_ok,
                    comment=f"changes={len(effective_changes)}, expected={assertion.expected_total_changes}",
                    evaluator=self.name,
                )
            )

        if assertion.forbidden_actions:
            forbidden = set(assertion.forbidden_actions)
            violations: list[str] = []
            for change in changes:
                actions = _extract_actions(change)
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
            subset_ok = _is_subset(assertion.expected_plan_subset, plan_json)
            scores.append(
                EvalScore(
                    name="plan_subset_match",
                    data_type="BOOLEAN",
                    value=1.0 if subset_ok else 0.0,
                    passed=subset_ok,
                    comment=(
                        "Expected plan JSON subset matched"
                        if subset_ok
                        else _describe_subset_mismatch(
                            assertion.expected_plan_subset, plan_json
                        )
                    ),
                    evaluator=self.name,
                )
            )

        return scores


def _extract_actions(change: dict[str, Any]) -> list[str]:
    change_obj = cast(dict[str, Any], change.get("change") or {})
    raw_actions = cast(list[Any], change_obj.get("actions") or [])
    return [str(a) for a in raw_actions]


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
        actions = _extract_actions(item)
        if req.actions and actions != req.actions:
            continue
        if req.after_subset:
            after = change_obj.get("after") or {}
            if not isinstance(after, dict):
                continue
            if not _is_subset(req.after_subset, after):
                continue
        return True
    return False


def _is_subset(expected: Any, actual: Any) -> bool:
    """Return True when ``expected`` recursively matches a subset of ``actual``."""
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        actual_map = cast(dict[str, Any], actual)
        for key, exp_val in cast(dict[str, Any], expected).items():
            if key not in actual_map:
                return False
            if not _is_subset(exp_val, actual_map[key]):
                return False
        return True

    if isinstance(expected, list):
        if not isinstance(actual, list):
            return False
        exp_list = cast(list[Any], expected)
        act_list = cast(list[Any], actual)
        if len(exp_list) > len(act_list):
            return False
        used: set[int] = set()

        def _match_idx(exp_i: int) -> bool:
            if exp_i == len(exp_list):
                return True
            for act_j, act_val in enumerate(act_list):
                if act_j in used:
                    continue
                if _is_subset(exp_list[exp_i], act_val):
                    used.add(act_j)
                    if _match_idx(exp_i + 1):
                        return True
                    used.remove(act_j)
            return False

        return _match_idx(0)

    if isinstance(expected, str) and expected.startswith("glob:"):
        return fnmatch.fnmatch(str(cast(object, actual)), expected.removeprefix("glob:"))

    return actual == expected


def _describe_subset_mismatch(
    expected: Any, actual: Any, path: str = "root"
) -> str:
    actual_type = type(cast(object, actual)).__name__
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return f"Plan subset mismatch at {path}: expected dict, got {actual_type}"
        actual_map = cast(dict[str, Any], actual)
        for key, exp_val in cast(dict[str, Any], expected).items():
            if key not in actual_map:
                return f"Plan subset mismatch at {path}.{key}: key missing"
            if not _is_subset(exp_val, actual_map[key]):
                return _describe_subset_mismatch(
                    exp_val, actual_map[key], f"{path}.{key}"
                )
    if isinstance(expected, list):
        if not isinstance(actual, list):
            return f"Plan subset mismatch at {path}: expected list, got {actual_type}"
        return f"Plan subset mismatch at {path}: expected items not satisfied by actual list"
    return f"Plan subset mismatch at {path}: expected {expected!r}, got {actual!r}"
