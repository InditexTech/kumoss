# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""The pull request title and description always fit `git.pr_*_max_length`.

Azure DevOps rejects descriptions over 4000 characters (issue #676), so the
service cuts whatever the LLM wrote before it reaches the git provider.
"""

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.application.services.pull_request_service import PullRequestService
from src.domains.dto import PullRequestDTO, ToolResultDTO
from src.shared.config import system_config
from src.shared.utils.text import utf16_len


def _llm_result(title: str, description: str) -> ToolResultDTO:
    return ToolResultDTO(
        name="generate_pull_request",
        tool_call_id="call-1",
        success=True,
        result={"title": title, "description": description},
    )


class TestPullRequestServiceLimits(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.llm_svc = AsyncMock()
        self.git_utils = AsyncMock()
        self.git_utils.create_pr.return_value = PullRequestDTO(
            id=1, url="https://example.invalid/pr/1", status="active"
        )
        self.svc = PullRequestService(
            session_ctx=MagicMock(),
            git_utils=self.git_utils,
            llm_service=self.llm_svc,
            tool_service=MagicMock(),
            template_service=AsyncMock(),
        )
        db = patch(
            "src.application.services.pull_request_service.DatabaseService",
            add_pull_request=AsyncMock(),
        )
        db.start()
        self.addCleanup(db.stop)

    async def _sent(self, title: str, description: str) -> dict[str, str]:
        self.llm_svc.generate.return_value = _llm_result(title, description)
        _ = await self.svc.create_pr()
        return self.git_utils.create_pr.await_args.kwargs

    def test_defaults_match_the_most_restrictive_provider(self):
        self.assertEqual(system_config.git.pr_description_max_length, 4000)
        self.assertEqual(system_config.git.pr_title_max_length, 255)

    async def test_short_payload_is_sent_verbatim(self):
        sent = await self._sent("Add bucket", "## Summary\nAdds a bucket.")

        self.assertEqual(sent["title"], "Add bucket")
        self.assertEqual(sent["description"], "## Summary\nAdds a bucket.")

    async def test_long_description_is_cut_to_the_default_limit(self):
        description = "## Changes\n" + "\n".join(
            f"- `azurerm_network_security_rule.rule_{i}` in `nsg.tf`"
            for i in range(400)
        )
        sent = await self._sent("Add NSG rules", description)

        self.assertGreater(utf16_len(description), 4000)
        self.assertLessEqual(utf16_len(sent["description"]), 4000)
        self.assertIn("truncated", sent["description"])

    async def test_configured_limits_are_honoured(self):
        with (
            patch.object(system_config.git, "pr_description_max_length", 200),
            patch.object(system_config.git, "pr_title_max_length", 20),
        ):
            sent = await self._sent("Add " + "x" * 100, "line\n" * 200)

        self.assertLessEqual(utf16_len(sent["title"]), 20)
        self.assertLessEqual(utf16_len(sent["description"]), 200)


if __name__ == "__main__":
    unittest.main()
