# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Materializes isolated Git workspaces with a local bare ``origin.git``.

Workspaces are placed under ``system_config.paths.upload_folder / "_evals"``
when the shared volume exists and is writable (required so the ``iac`` sidecar
container sees the exact same paths), falling back to
``Path(tempfile.gettempdir()) / "kumoss_evals"`` during unit tests outside
Docker.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import tempfile
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path

from src.shared.config import system_config

from evals.loader import resolve_repo_fixture
from evals.models import ScenarioSpec


def _terraform_gitignore_path() -> Path:
    return (
        Path(__file__).resolve().parents[2]
        / "src"
        / "infrastructure"
        / "filesystem"
        / "terraform.gitignore"
    )


def resolve_eval_workspaces_base(override_base: Path | None = None) -> Path:
    """Choose the shared ``/workspaces/_evals`` base when writable, else tempdir."""
    if override_base is not None:
        override_base.mkdir(parents=True, exist_ok=True)
        return override_base

    upload_folder = system_config.paths.upload_folder
    if upload_folder.is_dir() and os.access(upload_folder, os.W_OK):
        candidate = upload_folder / "_evals"
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except OSError:
            pass

    fallback = Path(tempfile.gettempdir()) / "kumoss_evals"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


@dataclass(frozen=True)
class MaterializedWorkspace:
    """Paths and git metadata for one materialized scenario workspace."""

    scenario_dir: Path
    origin_dir: Path
    repo_dir: Path
    branch_name: str


class WorkspaceFixtureBuilder:
    """Creates and tears down per-scenario Git repositories backed by a local bare remote."""

    def __init__(
        self,
        *,
        run_id: str,
        base_dir: Path | None = None,
        fixtures_dir: Path | None = None,
        keep_workspaces: bool = False,
    ) -> None:
        self._run_id: str = run_id
        self._base_dir: Path = resolve_eval_workspaces_base(base_dir)
        self._fixtures_dir: Path | None = fixtures_dir
        self._keep_workspaces: bool = keep_workspaces

    @contextmanager
    def build(self, scenario: ScenarioSpec) -> Generator[MaterializedWorkspace]:
        """Materialize a scenario workspace and remove it on exit unless kept."""
        safe_id = scenario.id.replace("/", "_")
        scenario_dir = self._base_dir / self._run_id / safe_id
        if scenario_dir.exists():
            shutil.rmtree(scenario_dir)
        scenario_dir.mkdir(parents=True, exist_ok=True)

        origin_dir = scenario_dir / "origin.git"
        repo_dir = scenario_dir / "repo"
        branch_name = f"eval/{safe_id}"

        try:
            self._init_git_repos(scenario, origin_dir, repo_dir, branch_name)
            yield MaterializedWorkspace(
                scenario_dir=scenario_dir,
                origin_dir=origin_dir,
                repo_dir=repo_dir,
                branch_name=branch_name,
            )
        finally:
            if not self._keep_workspaces and scenario_dir.exists():
                shutil.rmtree(scenario_dir, ignore_errors=True)

    @asynccontextmanager
    async def build_async(
        self, scenario: ScenarioSpec
    ) -> AsyncGenerator[MaterializedWorkspace]:
        """Async variant of ``build`` offloading blocking git/filesystem I/O to a worker thread."""
        safe_id = scenario.id.replace("/", "_")
        scenario_dir = self._base_dir / self._run_id / safe_id
        origin_dir = scenario_dir / "origin.git"
        repo_dir = scenario_dir / "repo"
        branch_name = f"eval/{safe_id}"

        def _setup() -> None:
            if scenario_dir.exists():
                shutil.rmtree(scenario_dir)
            scenario_dir.mkdir(parents=True, exist_ok=True)
            self._init_git_repos(scenario, origin_dir, repo_dir, branch_name)

        def _teardown() -> None:
            if not self._keep_workspaces and scenario_dir.exists():
                shutil.rmtree(scenario_dir, ignore_errors=True)

        try:
            await asyncio.to_thread(_setup)
            yield MaterializedWorkspace(
                scenario_dir=scenario_dir,
                origin_dir=origin_dir,
                repo_dir=repo_dir,
                branch_name=branch_name,
            )
        finally:
            await asyncio.to_thread(_teardown)

    def _init_git_repos(
        self,
        scenario: ScenarioSpec,
        origin_dir: Path,
        repo_dir: Path,
        branch_name: str,
    ) -> None:
        origin_dir.mkdir(parents=True, exist_ok=True)
        repo_dir.mkdir(parents=True, exist_ok=True)

        self._git(origin_dir, "init", "--bare", "-b", "main")
        self._git(repo_dir, "init", "-b", "main")
        self._git(repo_dir, "config", "user.name", "Kumoss")
        self._git(repo_dir, "config", "user.email", "kumoss@noreply.invalid")
        self._git(repo_dir, "config", "commit.gpgsign", "false")

        if scenario.context.repo_fixture:
            fixture_path = resolve_repo_fixture(
                scenario.context.repo_fixture,
                fixtures_dir=self._fixtures_dir,
            )
            _ = shutil.copytree(fixture_path, repo_dir, dirs_exist_ok=True)

        gitignore_dst = repo_dir / ".gitignore"
        gitignore_src = _terraform_gitignore_path()
        if not gitignore_dst.exists() and gitignore_src.is_file():
            _ = shutil.copy2(gitignore_src, gitignore_dst)

        self._git(repo_dir, "add", "-A")
        self._git(repo_dir, "commit", "--allow-empty", "-m", "Initial fixture")
        self._git(repo_dir, "remote", "add", "origin", origin_dir.resolve().as_posix())
        self._git(repo_dir, "push", "-u", "origin", "main")
        self._git(repo_dir, "remote", "set-head", "origin", "main")

        self._git(repo_dir, "checkout", "-b", branch_name)

        has_branch_changes = False
        if scenario.context.branch_files:
            for rel_path, content in scenario.context.branch_files.items():
                target = (repo_dir / rel_path).resolve()
                if not target.is_relative_to(repo_dir.resolve()):
                    raise ValueError(
                        f"branch_files path '{rel_path}' escapes repository root"
                    )
                target.parent.mkdir(parents=True, exist_ok=True)
                _ = target.write_text(content, encoding="utf-8")
            has_branch_changes = True

        if scenario.context.session_diff_patch:
            self._git_apply_patch(repo_dir, scenario.context.session_diff_patch)
            has_branch_changes = True

        if has_branch_changes:
            self._git(repo_dir, "add", "-A")
            self._git(repo_dir, "commit", "--allow-empty", "-m", "Session changes")

        self._git(repo_dir, "push", "-u", "origin", branch_name)

    @staticmethod
    def _git(cwd: Path, *args: str) -> None:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd.as_posix(),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"git {' '.join(args)} failed in {cwd}: {proc.stderr.strip() or proc.stdout.strip()}"
            )

    @staticmethod
    def _git_apply_patch(cwd: Path, patch_text: str) -> None:
        proc = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "-"],
            cwd=cwd.as_posix(),
            input=patch_text,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"git apply failed in {cwd}: {proc.stderr.strip() or proc.stdout.strip()}"
            )
