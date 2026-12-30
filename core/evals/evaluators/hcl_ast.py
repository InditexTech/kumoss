# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Deterministic Terraform HCL AST & regex evaluator powered by ``python-hcl2``."""

from __future__ import annotations

import fnmatch
import io
import re
from pathlib import Path
from typing import Any, cast, override

import hcl2
from lark.exceptions import LarkError

from evals.evaluators.base import BaseEvaluator, EvaluationArtifacts
from evals.models import EvalScore, ResourceAssertion
from src.shared.config import system_config


class HclAstEvaluator(BaseEvaluator):
    """Parses workspace ``.tf`` files and validates resources, variables, outputs, and patterns."""

    name: str = "hcl_ast"

    @override
    async def evaluate(self, artifacts: EvaluationArtifacts) -> list[EvalScore]:
        assertion = artifacts.scenario.assertions.hcl
        if assertion is None or artifacts.repo_dir is None:
            return []

        backend_override = system_config.paths.backend_override_filename
        tf_files = sorted(
            p
            for p in artifacts.repo_dir.rglob("*.tf")
            if ".terraform" not in p.parts
            and ".git" not in p.parts
            and p.name != backend_override
        )

        parsed_docs: list[dict[str, Any]] = []
        parse_errors: list[str] = []
        raw_texts: list[str] = []

        for path in tf_files:
            content = path.read_text(encoding="utf-8", errors="replace")
            raw_texts.append(content)
            try:
                doc = cast(dict[str, Any], hcl2.load(io.StringIO(content)))
                parsed_docs.append(doc)
            except (LarkError, OSError, ValueError, TypeError) as exc:
                rel = _relpath(path, artifacts.repo_dir)
                parse_errors.append(f"{rel}: {exc}")

        all_parsed = bool(tf_files) and not parse_errors
        scores: list[EvalScore] = []
        if assertion.must_parse_all_tf:
            scores.append(
                EvalScore(
                    name="hcl_parse_valid",
                    data_type="BOOLEAN",
                    value=1.0 if all_parsed else 0.0,
                    passed=all_parsed,
                    comment=(
                        f"Parsed {len(tf_files)} .tf file(s)"
                        if all_parsed
                        else (
                            "No .tf files found in workspace"
                            if not tf_files
                            else f"HCL parse errors: {'; '.join(parse_errors)}"
                        )
                    ),
                    evaluator=self.name,
                )
            )

        resources = _extract_resources(parsed_docs)
        variables = _extract_named_blocks(parsed_docs, "variable")
        outputs = _extract_named_blocks(parsed_docs, "output")

        if assertion.required_resources:
            missing_resources = [
                _describe_resource_assertion(req)
                for req in assertion.required_resources
                if not _matches_any_resource(resources, req)
            ]
            res_ok = not missing_resources
            scores.append(
                EvalScore(
                    name="hcl_required_resources",
                    data_type="BOOLEAN",
                    value=1.0 if res_ok else 0.0,
                    passed=res_ok,
                    comment=(
                        f"Matched all {len(assertion.required_resources)} required resource(s)"
                        if res_ok
                        else f"Unmatched required resources: {missing_resources}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.required_variables:
            missing_vars = [
                v for v in assertion.required_variables if v not in variables
            ]
            vars_ok = not missing_vars
            scores.append(
                EvalScore(
                    name="hcl_required_variables",
                    data_type="BOOLEAN",
                    value=1.0 if vars_ok else 0.0,
                    passed=vars_ok,
                    comment=(
                        "All required variables declared"
                        if vars_ok
                        else f"Missing variables: {missing_vars}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.required_outputs:
            missing_outputs = [
                o for o in assertion.required_outputs if o not in outputs
            ]
            out_ok = not missing_outputs
            scores.append(
                EvalScore(
                    name="hcl_required_outputs",
                    data_type="BOOLEAN",
                    value=1.0 if out_ok else 0.0,
                    passed=out_ok,
                    comment=(
                        "All required outputs declared"
                        if out_ok
                        else f"Missing outputs: {missing_outputs}"
                    ),
                    evaluator=self.name,
                )
            )

        combined_text = "\n".join(raw_texts)
        if assertion.required_patterns:
            missing_patterns = [
                pat
                for pat in assertion.required_patterns
                if re.search(pat, combined_text, re.MULTILINE) is None
            ]
            pat_ok = not missing_patterns
            scores.append(
                EvalScore(
                    name="hcl_required_patterns",
                    data_type="BOOLEAN",
                    value=1.0 if pat_ok else 0.0,
                    passed=pat_ok,
                    comment=(
                        "All required HCL patterns matched"
                        if pat_ok
                        else f"Unmatched required patterns: {missing_patterns}"
                    ),
                    evaluator=self.name,
                )
            )

        if assertion.forbidden_patterns:
            matched_forbidden = [
                pat
                for pat in assertion.forbidden_patterns
                if re.search(pat, combined_text, re.MULTILINE) is not None
            ]
            forb_ok = not matched_forbidden
            scores.append(
                EvalScore(
                    name="hcl_no_forbidden_patterns",
                    data_type="BOOLEAN",
                    value=1.0 if forb_ok else 0.0,
                    passed=forb_ok,
                    comment=(
                        "No forbidden HCL patterns found"
                        if forb_ok
                        else f"Matched forbidden patterns: {matched_forbidden}"
                    ),
                    evaluator=self.name,
                )
            )

        return scores


def _relpath(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def _unquote(value: str) -> str:
    """Strip literal surrounding quotes emitted by ``python-hcl2`` v8+."""
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def _extract_resources(
    docs: list[dict[str, Any]],
) -> list[tuple[str, str, dict[str, Any]]]:
    found: list[tuple[str, str, dict[str, Any]]] = []
    for doc in docs:
        blocks = doc.get("resource") or []
        if isinstance(blocks, dict):
            blocks = [blocks]
        for entry in blocks:
            if not isinstance(entry, dict):
                continue
            entry_map = cast(dict[str, Any], entry)
            for res_type, named in entry_map.items():
                if not isinstance(named, dict):
                    continue
                named_map = cast(dict[str, Any], named)
                for res_name, attrs in named_map.items():
                    if isinstance(attrs, dict):
                        found.append(
                            (
                                _unquote(str(res_type)),
                                _unquote(str(res_name)),
                                cast(dict[str, Any], attrs),
                            )
                        )
    return found


def _extract_named_blocks(docs: list[dict[str, Any]], block_key: str) -> set[str]:
    names: set[str] = set()
    for doc in docs:
        blocks = doc.get(block_key) or []
        if isinstance(blocks, dict):
            blocks = [blocks]
        for entry in blocks:
            if isinstance(entry, dict):
                entry_map = cast(dict[str, Any], entry)
                names.update(_unquote(str(k)) for k in entry_map)
    return names


def _matches_any_resource(
    resources: list[tuple[str, str, dict[str, Any]]],
    req: ResourceAssertion,
) -> bool:
    for res_type, res_name, attrs in resources:
        if res_type != req.type:
            continue
        if req.name is not None and not fnmatch.fnmatch(res_name, req.name):
            continue
        if _attributes_match(attrs, req.attributes):
            return True
    return False


def _attributes_match(actual: dict[str, Any], expected: dict[str, Any]) -> bool:
    for key, exp_val in expected.items():
        if key not in actual:
            return False
        if not _value_matches(actual[key], exp_val):
            return False
    return True


def _value_matches(actual: Any, expected: Any) -> bool:
    # python-hcl2 wraps nested blocks in single-element lists.
    if isinstance(actual, list) and not isinstance(expected, list):
        return any(_value_matches(item, expected) for item in cast(list[Any], actual))
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        return _attributes_match(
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
        actual_text = _unquote(str(cast(object, actual)))
        if expected.startswith("glob:"):
            return fnmatch.fnmatch(actual_text, expected.removeprefix("glob:"))
        return actual_text == expected
    return actual == expected


def _describe_resource_assertion(req: ResourceAssertion) -> str:
    label = f"{req.type}.{req.name}" if req.name else req.type
    if req.attributes:
        return f"{label}({req.attributes})"
    return label
