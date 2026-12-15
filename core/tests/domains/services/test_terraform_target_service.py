# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for TerraformTargetService.generate_session.

An empty target list would plan the whole root module, so the session
targets are never empty: no change means nothing to plan, and changes
without targets get one more attempt before the round fails.
"""

import unittest
from unittest.mock import AsyncMock, MagicMock

from src.domains.dto import ToolResultDTO
from src.domains.exceptions import GenerationDeclinedError
from src.domains.services.terraform_target_service import TerraformTargetService
from src.shared.exceptions import ExceptionHandler


def _targets(targets: list[str]) -> ToolResultDTO:
    return ToolResultDTO(
        name="targets",
        tool_call_id="call-1",
        success=True,
        result={"targets": targets},
    )


class TestGenerateSession(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.git = AsyncMock()
        self.git.get_changed_files.return_value = ["main.tf"]
        self.llm_svc = AsyncMock()
        self.service = TerraformTargetService(
            tool_service=MagicMock(),
            llm_service=self.llm_svc,
            template_service=AsyncMock(),
            git=self.git,
        )

    def __queries(self) -> list[str]:
        return [c.kwargs["query"] for c in self.llm_svc.generate.await_args_list]

    async def test_targets_are_returned_without_reading_the_branch(self):
        self.llm_svc.generate.return_value = _targets(["module.kv"])

        targets = await self.service.generate_session(MagicMock())

        self.assertEqual(targets, ["module.kv"])
        self.git.get_changed_files.assert_not_awaited()

    async def test_a_branch_without_changes_has_nothing_to_plan(self):
        self.llm_svc.generate.return_value = _targets([])
        self.git.get_changed_files.return_value = []

        with self.assertRaises(GenerationDeclinedError):
            _ = await self.service.generate_session(MagicMock())

        self.git.get_changed_files.assert_awaited_once_with(
            working_tree=False, diff_filter="AMD"
        )
        self.assertEqual(self.llm_svc.generate.await_count, 1)

    async def test_missing_targets_are_retried_with_the_changed_files(self):
        self.llm_svc.generate.side_effect = [_targets([]), _targets(["module.kv"])]

        targets = await self.service.generate_session(MagicMock())

        self.assertEqual(targets, ["module.kv"])
        self.assertIn("main.tf", self.__queries()[1])

    async def test_targets_still_missing_fail_the_round(self):
        self.llm_svc.generate.return_value = _targets([])

        with self.assertRaises(ExceptionHandler) as raised:
            _ = await self.service.generate_session(MagicMock())

        self.assertNotIsInstance(raised.exception, GenerationDeclinedError)
        self.assertIn("main.tf", raised.exception.message)
        self.assertEqual(self.llm_svc.generate.await_count, 2)
