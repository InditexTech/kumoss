# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Tests for GitUtils.snapshot and GitUtils.restore against a real repo.

They undo the files an agent leaves behind when it gives up, in a tree that
also holds things nobody may lose: a manifest that is not committed yet, and
the ignored files the engine works with.
"""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.infrastructure.filesystem import GitUtils
from src.shared.constants import GitProviderName


class TestGitSnapshot(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.work = self.tmp / "work"
        self.work.mkdir()
        self._git("init", "--quiet", "-b", "main")
        self._git("config", "user.email", "t@t")
        self._git("config", "user.name", "t")
        self._write("main.tf", "# reviewed\n")
        self._write("old.tf", "# old\n")
        self._write(".gitignore", "session.plan\n")
        self._git("add", ".")
        self._git("commit", "--quiet", "-m", "init")
        self.git = self._utils(self.work)

    def _utils(self, cwd: Path) -> GitUtils:
        return GitUtils(
            uri="file:///unused.git", git_provider=GitProviderName.GITHUB, cwd=cwd
        )

    def _git(self, *args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=self.work, text=True)

    def _write(self, name: str, content: str) -> None:
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        _ = path.write_text(content, encoding="utf-8")

    def _read(self, name: str) -> str:
        return (self.work / name).read_text(encoding="utf-8")

    def _abandon(self) -> None:
        self._write("main.tf", "# abandoned\n")
        self._write("modules/new/main.tf", "# abandoned\n")
        (self.work / "old.tf").unlink()

    def _assert_undone(self) -> None:
        self.assertEqual(self._read("main.tf"), "# reviewed\n")
        self.assertEqual(self._read("old.tf"), "# old\n")
        self.assertFalse((self.work / "modules").exists())

    async def test_edits_new_files_and_deletions_are_undone(self):
        snapshot = await self.git.snapshot()
        self._abandon()

        await self.git.restore(snapshot)

        self._assert_undone()
        self.assertEqual(self._git("status", "--porcelain"), "")

    async def test_uncommitted_and_ignored_files_are_kept(self):
        self._write("kumoss.yaml", "answers: 1\n")
        self._write("session.plan", "plan v1")
        snapshot = await self.git.snapshot()
        self._abandon()
        self._write("kumoss.yaml", "answers: 2\n")
        self._write("session.plan", "plan v2")

        await self.git.restore(snapshot)

        self._assert_undone()
        self.assertEqual(self._read("kumoss.yaml"), "answers: 1\n")
        self.assertEqual(self._read("session.plan"), "plan v2")

    async def test_a_commit_made_since_is_undone_by_the_next_one(self):
        snapshot = await self.git.snapshot()
        self._abandon()
        self._git("add", "-A")
        self._git("commit", "--quiet", "-m", "first attempt")

        await self.git.restore(snapshot)

        self._assert_undone()
        self._git("add", "-A")
        self._git("commit", "--quiet", "-m", "undo")
        self.assertEqual(self._git("diff", "HEAD~2", "HEAD"), "")

    async def test_a_root_module_below_the_repository_root(self):
        self._write("envs/dev/main.tf", "# dev\n")
        self.git = self._utils(self.work / "envs/dev")
        snapshot = await self.git.snapshot()
        self._abandon()

        await self.git.restore(snapshot)

        self._assert_undone()
        self.assertEqual(self._read("envs/dev/main.tf"), "# dev\n")

    async def test_a_snapshot_does_not_make_a_plan_stale(self):
        self._write("kumoss.yaml", "answers: 1\n")
        before = await self.git.get_workspace_revision()

        _ = await self.git.snapshot()

        self.assertEqual(await self.git.get_workspace_revision(), before)


if __name__ == "__main__":
    unittest.main()
