# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any, override

import evals  # noqa: F401 - ensures bootstrap env defaults
from evals.evaluators.base import EvaluationArtifacts
from evals.evaluators.llm_judge import LLMJudgeEvaluator
from evals.harness.recording_tracer import RecordingTracer
from evals.models import ScenarioSpec, TrajectorySummary
from src.domains.dto import (
    LLMMetadata,
    LLMResponseDTO,
    ToolCallDTO,
    ToolDefinitionDTO,
    ToolResultDTO,
)
from src.domains.entities.history import History
from src.domains.interfaces.llm_interface import ILLMProvider
from src.domains.services.tracer_service import TracerService, trace_llm
from src.shared.config import system_config


class _MockJudgeLLM(ILLMProvider):
    def __init__(self, verdicts: list[dict[str, Any]]) -> None:
        self._verdicts: list[dict[str, Any]] = verdicts
        self._last_invocation_params: dict[str, Any] | None = {}
        self.calls: int = 0
        self.messages: list[str | list[ToolResultDTO]] = []

    @property
    def model(self) -> str:
        return "mock/judge-v1"

    @trace_llm
    @override
    async def inference(
        self,
        msg: str | list[ToolResultDTO],
        system_prompt: str | None = None,
        tools: list[ToolDefinitionDTO] | None = None,
        history: History | None = None,
        thinking: bool = False,
        notice: str | None = None,
    ) -> LLMResponseDTO:
        _ = (system_prompt, tools, history, thinking, notice)
        self.calls += 1
        self.messages.append(msg)
        return LLMResponseDTO(
            text="",
            metadata=LLMMetadata(
                input_tokens=120,
                output_tokens=60,
                finish_reason="tool_use",
                model=self.model,
            ),
            tool_calls=[
                ToolCallDTO(
                    id="judge-call-1",
                    name="submit_eval_verdict",
                    parameters={"verdicts": self._verdicts},
                )
            ],
        )


class TestLLMJudgeMocked(unittest.IsolatedAsyncioTestCase):
    async def test_judge_sentinel_tool_terminates_and_scores_criteria(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "judge-test",
                "name": "Judge Test",
                "tier": "tier2",
                "target": "generate_validate",
                "query": "Create encrypted S3 bucket",
                "assertions": {
                    "judge_criteria": [
                        {
                            "id": "encryption",
                            "description": "Bucket configures server-side encryption",
                            "required": True,
                        },
                        {
                            "id": "naming",
                            "description": "Uses clear naming convention",
                            "required": False,
                        },
                    ]
                },
            }
        )
        mock_llm = _MockJudgeLLM(
            verdicts=[
                {
                    "criterion_id": "encryption",
                    "passed": True,
                    "rationale": "Found aws_s3_bucket_server_side_encryption_configuration.",
                },
                {
                    "criterion_id": "naming",
                    "passed": False,
                    "rationale": "Generic resource label used.",
                },
            ]
        )

        tracer = RecordingTracer(delegate=None)
        token = TracerService.set_current_tracer(tracer)
        try:
            evaluator = LLMJudgeEvaluator(judge_llm_provider=mock_llm)
            scores = await evaluator.evaluate(
                EvaluationArtifacts(
                    scenario=spec,
                    trajectory=TrajectorySummary(),
                    git_diff='+resource "aws_s3_bucket_server_side_encryption_configuration" "s" {}\n',
                )
            )
        finally:
            TracerService.reset_current_tracer(token)

        self.assertEqual(mock_llm.calls, 1)
        self.assertEqual(len(tracer.chains), 1)
        self.assertTrue(tracer.chains[0].completed)

        by_name = {s.name: s for s in scores}
        self.assertTrue(by_name["judge.encryption"].passed)
        # Advisory criterion failed -> value is 0.0, but gate stays passed=True
        self.assertEqual(by_name["judge.naming"].value, 0.0)
        self.assertTrue(by_name["judge.naming"].passed)
        self.assertEqual(by_name["judge_pass_rate"].value, 0.5)
        self.assertTrue(by_name["judge_pass_rate"].passed)

    async def test_required_criterion_failure_fails_judge_gate(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "judge-fail",
                "name": "Judge Fail",
                "tier": "tier2",
                "target": "generate_validate",
                "query": "Create encrypted S3 bucket",
                "assertions": {
                    "judge_criteria": [
                        {
                            "id": "encryption",
                            "description": "Bucket configures server-side encryption",
                            "required": True,
                        }
                    ]
                },
            }
        )
        mock_llm = _MockJudgeLLM(
            verdicts=[
                {
                    "criterion_id": "encryption",
                    "passed": False,
                    "rationale": "No encryption resource present.",
                }
            ]
        )
        tracer = RecordingTracer(delegate=None)
        token = TracerService.set_current_tracer(tracer)
        try:
            scores = await LLMJudgeEvaluator(judge_llm_provider=mock_llm).evaluate(
                EvaluationArtifacts(scenario=spec, trajectory=TrajectorySummary())
            )
        finally:
            TracerService.reset_current_tracer(token)

        by_name = {s.name: s for s in scores}
        self.assertFalse(by_name["judge.encryption"].passed)
        self.assertFalse(by_name["judge_pass_rate"].passed)

    async def test_judge_query_excludes_backend_override_file(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "judge-exclude-backend-override",
                "name": "Judge Exclude Backend Override",
                "tier": "tier2",
                "target": "crud_end_to_end",
                "query": "Create encrypted S3 bucket",
                "assertions": {
                    "judge_criteria": [
                        {
                            "id": "encryption",
                            "description": "Bucket configures server-side encryption",
                            "required": True,
                        }
                    ]
                },
            }
        )
        mock_llm = _MockJudgeLLM(
            verdicts=[
                {
                    "criterion_id": "encryption",
                    "passed": True,
                    "rationale": "Main config verified.",
                }
            ]
        )

        with tempfile.TemporaryDirectory() as tmp:
            repo_dir = Path(tmp)
            (repo_dir / "main.tf").write_text(
                'resource "aws_s3_bucket" "app" {\n  bucket = "orders-dev"\n}\n',
                encoding="utf-8",
            )
            override_name = system_config.paths.backend_override_filename
            (repo_dir / override_name).write_text(
                'terraform {\n  backend "s3" {\n'
                '    bucket     = "kumoss-terraform-state"\n'
                '    access_key = "SUPER_SECRET_ACCESS"\n'
                '    secret_key = "SUPER_SECRET_KEY"\n'
                "  }\n}\n",
                encoding="utf-8",
            )

            tracer = RecordingTracer(delegate=None)
            token = TracerService.set_current_tracer(tracer)
            try:
                scores = await LLMJudgeEvaluator(judge_llm_provider=mock_llm).evaluate(
                    EvaluationArtifacts(
                        scenario=spec,
                        trajectory=TrajectorySummary(),
                        repo_dir=repo_dir,
                    )
                )
            finally:
                TracerService.reset_current_tracer(token)

        self.assertEqual(mock_llm.calls, 1)
        self.assertTrue(all(s.passed for s in scores))
        prompt_msg = mock_llm.messages[0]
        self.assertIsInstance(prompt_msg, str)
        assert isinstance(prompt_msg, str)
        self.assertIn("main.tf", prompt_msg)
        self.assertIn("orders-dev", prompt_msg)
        self.assertNotIn(override_name, prompt_msg)
        self.assertNotIn("SUPER_SECRET_ACCESS", prompt_msg)
        self.assertNotIn("SUPER_SECRET_KEY", prompt_msg)
