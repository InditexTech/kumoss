# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""How ``_make_runner`` settles a session's final status.

A handler that returns normally leaves the session COMPLETED, unless it
already recorded an end state of its own: UNCOMPLETED (request filtered
out) or FAILED (e.g. a failed apply). Those must not be overwritten.
"""

import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from src.api.v1.terraform import _make_runner
from src.domains.entities import SessionContext
from src.domains.value_objects import ProviderScope
from src.shared.constants import OperationType, SessionStatus


def _session_ctx() -> SessionContext:
    return SessionContext(
        id=uuid4(),
        user_id="1",
        round_id=1,
        repo_uri="https://dev.azure.com/org/proj/_git/repo",
        providers=(ProviderScope("azurerm", "sub-123"),),
        branch_name="Kumoss/x",
        root_module_path="infra",
        operation_type=OperationType.GENERATE,
        history=[],
        chat_history=[],
    )


class TestRunnerFinalStatus(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = AsyncMock()
        self.release = AsyncMock()
        orchestration = MagicMock(acquire=AsyncMock(), release=self.release)
        workspace = MagicMock(setup_call_dir=AsyncMock(return_value=Path("/w/c")))
        workspace.root_module_dir.return_value = Path("/w/c/infra")
        for target, value in (
            ("src.api.v1.terraform._orchestration", orchestration),
            ("src.api.v1.terraform._workspace", workspace),
            ("src.api.v1.terraform.tracer", MagicMock()),
            ("src.api.v1.terraform.LangfuseTracer", MagicMock()),
            ("src.api.v1.terraform.DatabaseService", self.db),
            ("src.api.v1.terraform.NotificationServiceClient", AsyncMock()),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    async def _run_with_last_status(self, status: SessionStatus) -> SessionContext:
        self.db.get_last_status.return_value = MagicMock(status=status)
        ctx = _session_ctx()

        async def build(_ctx):
            return AsyncMock()

        # inputs=None: the apply path, which runs on an already-pinned plan.
        await _make_runner(ctx, build)()
        return ctx

    async def test_a_normal_run_is_marked_completed(self):
        ctx = await self._run_with_last_status(SessionStatus.REPORT)

        self.db.mark_completed.assert_awaited_once_with(ctx.id, ctx.operation.name)
        self.release.assert_awaited_once_with(ctx.id)

    async def test_a_failed_status_is_not_overwritten_with_completed(self):
        ctx = await self._run_with_last_status(SessionStatus.FAILED)

        self.db.mark_completed.assert_not_awaited()
        self.db.mark_failed.assert_not_awaited()  # the handler already did
        self.release.assert_awaited_once_with(ctx.id)

    async def test_an_uncompleted_status_is_not_overwritten_with_completed(self):
        await self._run_with_last_status(SessionStatus.UNCOMPLETED)

        self.db.mark_completed.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
