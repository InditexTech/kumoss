# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""LLM-as-Judge evaluator using a dedicated sentinel tool through ``LLMOrchestrationService``.

Runs at ``temperature=0.0`` via a custom ``IToolRegistry`` exposing a single
sentinel tool ``submit_eval_verdict`` whose arguments validate into a truthy
Pydantic ``JudgeReport``. Routing through ``LLMOrchestrationService.generate``
with ``PromptsLibrary.IAC_GENERATOR`` ensures ``__select_model`` selects the
configured judge provider and ``@trace_chain`` nests the judge span cleanly
under the active scenario trace without raising ``TracerRootContextError``.
"""

from __future__ import annotations

import json
from typing import Any, override

from pydantic import BaseModel, Field, ValidationError
from src.domains.dto import (
    PromptTemplateDTO,
    ToolCallDTO,
    ToolDefinitionDTO,
    ToolResultDTO,
)
from src.domains.interfaces.llm_interface import ILLMProvider
from src.domains.interfaces.tool_registry_interface import IToolRegistry
from src.domains.services.llm_service import LLMOrchestrationService
from src.domains.services.tool_service import ToolOrchestrationService
from src.shared.constants import PromptsLibrary, ToolContext

from evals.evaluators.base import BaseEvaluator, EvaluationArtifacts
from evals.harness.otel_bridge import eval_judge_context
from evals.models import EvalScore, JudgeCriterion

_SENTINEL_TOOL_NAME = "submit_eval_verdict"

_JUDGE_SYSTEM_PROMPT = """You are an impartial Infrastructure-as-Code evaluation judge.
Review the scenario prompt, generated Terraform diff, plan summary, and workspace files
against each numbered rubric criterion strictly and objectively.

Call `submit_eval_verdict` exactly once with a verdict for EVERY criterion id listed in
the user message. Do not invent extra criteria and do not omit any criterion id.
Keep each rationale concise (1-2 sentences) citing concrete evidence from the diff or files."""


class CriterionVerdict(BaseModel):
    """Single rubric criterion verdict returned by the judge LLM."""

    criterion_id: str = Field(min_length=1)
    passed: bool
    rationale: str = Field(min_length=1)


class JudgeReport(BaseModel):
    """Structured report validated from ``submit_eval_verdict`` tool parameters."""

    verdicts: list[CriterionVerdict] = Field(min_length=1)


class JudgeToolRegistry(IToolRegistry):
    """Minimal ``IToolRegistry`` offering only the ``submit_eval_verdict`` sentinel tool."""

    def __init__(self) -> None:
        self._tool_def: ToolDefinitionDTO = ToolDefinitionDTO(
            name=_SENTINEL_TOOL_NAME,
            description=(
                "Submit structured pass/fail verdicts and rationales for every "
                + "evaluation criterion."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "verdicts": {
                        "type": "array",
                        "description": "One verdict object per rubric criterion id.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "criterion_id": {"type": "string"},
                                "passed": {"type": "boolean"},
                                "rationale": {"type": "string"},
                            },
                            "required": ["criterion_id", "passed", "rationale"],
                        },
                    }
                },
                "required": ["verdicts"],
            },
            context=ToolContext.GENERAL_TASK_COMPLETION,
            single_use=False,
            mutates_workspace=False,
        )

    @override
    def get_available_tools(self, context: ToolContext) -> list[ToolDefinitionDTO]:
        _ = context
        return [self._tool_def]

    @override
    def get_tool_definition(self, tool_name: str) -> ToolDefinitionDTO:
        if tool_name != _SENTINEL_TOOL_NAME:
            raise KeyError(f"Unknown judge tool '{tool_name}'")
        return self._tool_def

    @override
    async def execute_tool(self, tool_call: ToolCallDTO) -> ToolResultDTO:
        if tool_call.name != _SENTINEL_TOOL_NAME:
            return ToolResultDTO(
                name=tool_call.name,
                tool_call_id=tool_call.id,
                success=False,
                result=None,
                error_message=f"Unknown tool '{tool_call.name}'",
            )
        raw_verdicts = tool_call.parameters.get("verdicts")
        if isinstance(raw_verdicts, str):
            try:
                raw_verdicts = json.loads(raw_verdicts)
            except ValueError:
                pass
        try:
            report = JudgeReport.model_validate({"verdicts": raw_verdicts})
        except ValidationError as exc:
            return ToolResultDTO(
                name=tool_call.name,
                tool_call_id=tool_call.id,
                success=False,
                result=None,
                error_message=exc.json(),
            )
        # Return the truthy JudgeReport instance so LLMOrchestrationService.__sentinel_executed stops the loop.
        return ToolResultDTO(
            name=tool_call.name,
            tool_call_id=tool_call.id,
            success=True,
            result=report,
            error_message=None,
        )

    @override
    def validate_tool_parameters(
        self, tool_name: str, parameters: dict[str, Any]
    ) -> bool:
        return tool_name == _SENTINEL_TOOL_NAME and "verdicts" in parameters


class LLMJudgeEvaluator(BaseEvaluator):
    """Scores qualitative rubric criteria using an LLM judge at ``temperature=0.0``."""

    name: str = "llm_judge"

    def __init__(self, judge_llm_provider: ILLMProvider) -> None:
        registry = JudgeToolRegistry()
        self._tool_svc: ToolOrchestrationService = ToolOrchestrationService(
            tool_registry=registry
        )
        self._llm_svc: LLMOrchestrationService = LLMOrchestrationService(
            main_llm_provider=judge_llm_provider,
            small_llm_provider=judge_llm_provider,
            tool_service=self._tool_svc,
        )

    @override
    async def evaluate(self, artifacts: EvaluationArtifacts) -> list[EvalScore]:
        criteria = artifacts.scenario.assertions.judge_criteria
        if not criteria:
            return []

        query = _build_judge_query(artifacts, criteria)
        sentinel = self._tool_svc.get_sentinel_tool(ToolContext.GENERAL_TASK_COMPLETION)
        with eval_judge_context():
            result = await self._llm_svc.generate(
                query=query,
                tools=[sentinel],
                sentinel_tool=None,
                prompt=PromptTemplateDTO(
                    type=PromptsLibrary.IAC_GENERATOR,
                    prompt=_JUDGE_SYSTEM_PROMPT,
                ),
            )

        report = result.result
        if not isinstance(report, JudgeReport):
            return [
                EvalScore(
                    name="judge_pass_rate",
                    data_type="NUMERIC",
                    value=0.0,
                    passed=False,
                    comment=f"Judge did not return a valid JudgeReport: {result.error_message}",
                    evaluator=self.name,
                )
            ]

        verdicts_by_id = {v.criterion_id: v for v in report.verdicts}
        scores: list[EvalScore] = []
        passed_count = 0
        required_all_passed = True

        for criterion in criteria:
            verdict = verdicts_by_id.get(criterion.id)
            if verdict is None:
                c_passed = False
                rationale = f"Judge omitted verdict for criterion '{criterion.id}'"
            else:
                c_passed = verdict.passed
                rationale = verdict.rationale

            if c_passed:
                passed_count += 1
            elif criterion.required:
                required_all_passed = False

            scores.append(
                EvalScore(
                    name=f"judge.{criterion.id}",
                    data_type="BOOLEAN",
                    value=1.0 if c_passed else 0.0,
                    passed=(c_passed if criterion.required else True),
                    comment=rationale,
                    evaluator=self.name,
                )
            )

        pass_rate = passed_count / len(criteria)
        scores.append(
            EvalScore(
                name="judge_pass_rate",
                data_type="NUMERIC",
                value=round(pass_rate, 4),
                passed=required_all_passed,
                comment=f"{passed_count}/{len(criteria)} criteria passed",
                evaluator=self.name,
            )
        )
        return scores


def _build_judge_query(
    artifacts: EvaluationArtifacts, criteria: list[JudgeCriterion]
) -> str:
    sections: list[str] = [
        f"## Scenario: {artifacts.scenario.name} ({artifacts.scenario.id})",
        f"### User Query\n{artifacts.scenario.query}",
    ]
    if artifacts.git_diff:
        sections.append(
            f"### Git Diff (main...HEAD)\n```diff\n{artifacts.git_diff[:12000]}\n```"
        )
    if artifacts.plan_text:
        sections.append(
            f"### Terraform Plan / Validation Output\n```text\n{artifacts.plan_text[:8000]}\n```"
        )
    if artifacts.repo_dir is not None and artifacts.repo_dir.is_dir():
        from src.shared.config import system_config

        tf_snippets: list[str] = []
        for path in sorted(artifacts.repo_dir.rglob("*.tf")):
            if (
                ".terraform" in path.parts
                or ".git" in path.parts
                or path.name == system_config.paths.backend_override_filename
            ):
                continue
            rel = path.relative_to(artifacts.repo_dir).as_posix()
            tf_snippets.append(
                f"#### {rel}\n```hcl\n{path.read_text(encoding='utf-8', errors='replace')[:4000]}\n```"
            )
        if tf_snippets:
            sections.append(
                "### Workspace Terraform Files\n" + "\n\n".join(tf_snippets)
            )

    rubric_lines = [
        f"- `{c.id}` ({'required' if c.required else 'advisory'}): {c.description}"
        for c in criteria
    ]
    sections.append("### Criteria to Judge\n" + "\n".join(rubric_lines))
    return "\n\n".join(sections)
