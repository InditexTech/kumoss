# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Deterministic evaluator for agent tool usage, ordering, per-tool budgets, and arguments."""

from __future__ import annotations

import fnmatch
import re
from collections import Counter
from typing import Any, cast, override

from evals.evaluators.base import BaseEvaluator, EvaluationArtifacts
from evals.harness.recording_tracer import ToolCallRecord
from evals.models import EvalScore, ToolCallMatcher


class ToolUsageEvaluator(BaseEvaluator):
    """Validates required/forbidden tools, subsequence order, per-tool limits, and arguments."""

    name: str = "tool_usage"

    @override
    async def evaluate(self, artifacts: EvaluationArtifacts) -> list[EvalScore]:
        assertion = artifacts.scenario.assertions.tool_usage
        if assertion is None:
            return []

        scoped_calls = _filter_by_chain(artifacts.tool_calls, assertion.chain)
        called_names = [call.name for call in scoped_calls]
        called_set = set(called_names)
        scores: list[EvalScore] = []

        if assertion.must_call:
            missing = [t for t in assertion.must_call if t not in called_set]
            ok = not missing
            scores.append(
                EvalScore(
                    name="tool_usage_required",
                    data_type="BOOLEAN",
                    value=1.0 if ok else 0.0,
                    passed=ok,
                    comment=(
                        f"Called all required tool(s): {assertion.must_call}"
                        if ok
                        else f"Missing required tool(s): {missing} (called: {sorted(called_set)})"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.must_not_call:
            forbidden_hits = [t for t in assertion.must_not_call if t in called_set]
            ok = not forbidden_hits
            scores.append(
                EvalScore(
                    name="tool_usage_no_forbidden",
                    data_type="BOOLEAN",
                    value=1.0 if ok else 0.0,
                    passed=ok,
                    comment=(
                        "No forbidden tools called"
                        if ok
                        else f"Forbidden tool(s) called: {forbidden_hits}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.required_order:
            failed_orders = [
                seq
                for seq in assertion.required_order
                if not _is_subsequence(seq, called_names)
            ]
            ok = not failed_orders
            scores.append(
                EvalScore(
                    name="tool_usage_order",
                    data_type="BOOLEAN",
                    value=1.0 if ok else 0.0,
                    passed=ok,
                    comment=(
                        f"Matched {len(assertion.required_order)} required tool order(s)"
                        if ok
                        else f"Tool order not satisfied: {failed_orders} (actual: {called_names})"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.max_calls_per_tool or assertion.max_errors_per_tool:
            call_counts = Counter(called_names)
            error_counts = Counter(
                call.name for call in scoped_calls if not call.success
            )
            breaches: list[str] = []
            for tool_name, limit in assertion.max_calls_per_tool.items():
                actual = call_counts.get(tool_name, 0)
                if actual > limit:
                    breaches.append(f"{tool_name} calls={actual} > max {limit}")
            for tool_name, limit in assertion.max_errors_per_tool.items():
                actual = error_counts.get(tool_name, 0)
                if actual > limit:
                    breaches.append(f"{tool_name} errors={actual} > max {limit}")
            ok = not breaches
            scores.append(
                EvalScore(
                    name="tool_usage_per_tool_limits",
                    data_type="BOOLEAN",
                    value=1.0 if ok else 0.0,
                    passed=ok,
                    comment=(
                        "All per-tool call and error budgets respected"
                        if ok
                        else "; ".join(breaches)
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.expected_calls:
            unmatched: list[str] = []
            for matcher in assertion.expected_calls:
                target_chain = matcher.chain or assertion.chain
                candidates = _filter_by_chain(artifacts.tool_calls, target_chain)
                if not any(
                    _matches_call(call, matcher, check_success=matcher.must_succeed)
                    for call in candidates
                ):
                    unmatched.append(_describe_matcher(matcher))
            ok = not unmatched
            scores.append(
                EvalScore(
                    name="tool_usage_expected_calls",
                    data_type="BOOLEAN",
                    value=1.0 if ok else 0.0,
                    passed=ok,
                    comment=(
                        f"Matched all {len(assertion.expected_calls)} expected tool call(s)"
                        if ok
                        else f"Unmatched expected tool call(s): {unmatched}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.forbidden_calls:
            matched_forbidden: list[str] = []
            for matcher in assertion.forbidden_calls:
                target_chain = matcher.chain or assertion.chain
                candidates = _filter_by_chain(artifacts.tool_calls, target_chain)
                # Forbidden calls match regardless of whether the call succeeded or failed.
                if any(
                    _matches_call(call, matcher, check_success=False)
                    for call in candidates
                ):
                    matched_forbidden.append(_describe_matcher(matcher))
            ok = not matched_forbidden
            scores.append(
                EvalScore(
                    name="tool_usage_forbidden_calls",
                    data_type="BOOLEAN",
                    value=1.0 if ok else 0.0,
                    passed=ok,
                    comment=(
                        "No forbidden tool call patterns matched"
                        if ok
                        else f"Matched forbidden tool call(s): {matched_forbidden}"
                    ),
                    evaluator=self.name,
                )
            )

        return scores


def _filter_by_chain(
    calls: list[ToolCallRecord], chain: str | None
) -> list[ToolCallRecord]:
    if chain is None:
        return calls
    return [c for c in calls if c.chain_type == chain]


def _is_subsequence(required: list[str], actual: list[str]) -> bool:
    if not required:
        return True
    idx = 0
    for name in actual:
        if name == required[idx]:
            idx += 1
            if idx == len(required):
                return True
    return False


def _matches_call(
    call: ToolCallRecord, matcher: ToolCallMatcher, *, check_success: bool
) -> bool:
    if call.name != matcher.name:
        return False
    if check_success and not call.success:
        return False
    return not matcher.parameters or _params_match(call.parameters, matcher.parameters)


def _params_match(actual: dict[str, Any], expected: dict[str, Any]) -> bool:
    for key, exp_val in expected.items():
        if key not in actual:
            return False
        if not _value_matches(actual[key], exp_val):
            return False
    return True


def _value_matches(actual: Any, expected: Any) -> bool:
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        return _params_match(
            cast(dict[str, Any], actual), cast(dict[str, Any], expected)
        )
    if isinstance(expected, list):
        if not isinstance(actual, list):
            return False
        actual_list = cast(list[Any], actual)
        expected_list = cast(list[Any], expected)
        return all(
            any(_value_matches(a, e) for a in actual_list) for e in expected_list
        )
    if isinstance(expected, str):
        actual_text = str(cast(object, actual))
        if expected.startswith("regex:"):
            return re.search(expected.removeprefix("regex:"), actual_text) is not None
        if expected.startswith("glob:"):
            return fnmatch.fnmatch(actual_text, expected.removeprefix("glob:"))
        if "*" in expected or "?" in expected:
            return fnmatch.fnmatch(actual_text, expected)
        return actual_text == expected
    return actual == expected


def _describe_matcher(matcher: ToolCallMatcher) -> str:
    prefix = f"[{matcher.chain}] " if matcher.chain else ""
    if matcher.parameters:
        return f"{prefix}{matcher.name}({matcher.parameters})"
    return f"{prefix}{matcher.name}"
