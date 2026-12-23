# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""In-memory persistence, session, workspace, and config shims for evals.

Isolates evaluation runs from Postgres, Redis, S3/RustFS, and the production
workspace pinning rename so scenarios run cleanly without mutating live state.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from contextlib import AbstractAsyncContextManager, asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Self, final, override
from unittest.mock import patch
from uuid import UUID

from src.domains.dto import PullRequestRef
from src.domains.entities import History, SessionContext
from src.domains.exceptions import ObjectNotFound
from src.domains.interfaces.object_storage_interface import IObjectStorage
from src.domains.interfaces.workspace_interface import IWorkspace
from src.domains.services.database_service import DatabaseService
from src.domains.services.llm_service import LLMOrchestrationService
from src.domains.services.session_service import SessionService
from src.domains.services.template_service import TemplateOrchestrationService
from src.domains.value_objects import Status
from src.infrastructure.external.notification_service import NotificationServiceClient
from src.shared.config import system_config
from src.shared.constants import PanelRole, ReportType, SessionStatus


@dataclass
class StoredObject:
    key: str
    data: bytes
    content_type: str
    metadata: dict[str, str]


class InMemoryObjectStorage(IObjectStorage):
    """In-memory ``IObjectStorage`` capturing all artifacts written during an eval."""

    def __init__(self) -> None:
        self.objects: dict[str, StoredObject] = {}

    @override
    async def ensure_bucket(self) -> None:
        pass

    @override
    async def put(
        self, key: str, data: bytes, content_type: str, metadata: dict[str, str]
    ) -> None:
        self.objects[key] = StoredObject(
            key=key,
            data=data,
            content_type=content_type,
            metadata=dict(metadata),
        )

    @property
    @override
    def metadata_header_prefix(self) -> str:
        return "x-amz-meta-"

    @override
    async def get(self, key: str) -> bytes:
        stored = self.objects.get(key)
        if stored is None:
            raise ObjectNotFound(message=f"Object '{key}' not found", error_code=404)
        return stored.data

    @override
    async def exists(self, key: str) -> bool:
        return key in self.objects

    @override
    async def delete(self, key: str) -> None:
        _ = self.objects.pop(key, None)

    @override
    def presigned_get_url(self, key: str, expires_in: int | None = None) -> str:
        _ = expires_in
        return f"memory://{key}"


class InMemoryDatabaseShim:
    """Context manager patching ``DatabaseService`` static methods in memory."""

    def __init__(self) -> None:
        self.rounds: dict[int, tuple[UUID, str]] = {}
        self.statuses: dict[UUID, list[Status]] = {}
        self.histories: dict[UUID, list[dict[str, str]]] = {}
        self.locks: dict[UUID, bool] = {}
        self.reports: list[dict[str, Any]] = []
        self.compliance_checks: list[dict[str, Any]] = []
        self.terraform_plans: list[dict[str, Any]] = []
        self.code_changes: list[dict[str, Any]] = []
        self.notifications: list[dict[str, Any]] = []
        self._next_id: int = 0
        self._patches: list[Any] = []

    async def _record_notify(self, **kwargs: Any) -> None:
        self.notifications.append(dict(kwargs))
        return None

    def _alloc_id(self) -> int:
        self._next_id += 1
        return self._next_id

    async def create_round(self, session_id: UUID, query: str) -> int:
        rid = self._alloc_id()
        self.rounds[rid] = (session_id, query)
        return rid

    async def mark_session_status(
        self,
        session_id: UUID,
        status: SessionStatus,
        msg: str,
        round_id: int | None = None,
    ) -> None:
        _ = round_id
        self.statuses.setdefault(session_id, []).append(Status(status=status, msg=msg))

    async def update_history(self, ctx: SessionContext) -> None:
        self.histories[ctx.id] = ctx.history.serialize()

    async def set_lock(self, session_id: UUID, lock: bool) -> bool:
        self.locks[session_id] = lock
        return True

    async def is_session_blocked(self, session_id: UUID) -> bool:
        return self.locks.get(session_id, False)

    async def get_last_status(self, session_id: UUID) -> Status:
        history = self.statuses.get(session_id)
        if history:
            return history[-1]
        return Status(status=SessionStatus.STARTED, msg="Eval session started")

    async def get_pull_requests(self, session_id: UUID) -> list[PullRequestRef]:
        _ = session_id
        return []

    async def list_emails_with_panel_role(self, minimum: PanelRole) -> list[str]:
        _ = minimum
        return []

    async def add_report(
        self,
        round_id: int,
        report_type: ReportType,
        uri: str,
        content_type: str,
        file_size_bytes: int,
    ) -> int:
        rid = self._alloc_id()
        self.reports.append(
            {
                "id": rid,
                "round_id": round_id,
                "report_type": report_type,
                "uri": uri,
                "content_type": content_type,
                "file_size_bytes": file_size_bytes,
            }
        )
        return rid

    async def add_compliance_check(
        self,
        round_id: int,
        passed: bool,
        uri: str,
        content_type: str,
        file_size_bytes: int,
    ) -> int:
        cid = self._alloc_id()
        self.compliance_checks.append(
            {
                "id": cid,
                "round_id": round_id,
                "passed": passed,
                "uri": uri,
                "content_type": content_type,
                "file_size_bytes": file_size_bytes,
            }
        )
        return cid

    async def add_terraform_plan(
        self,
        round_id: int,
        targets: list[str],
        uri: str,
        content_type: str,
        file_size_bytes: int,
    ) -> int:
        pid = self._alloc_id()
        self.terraform_plans.append(
            {
                "id": pid,
                "round_id": round_id,
                "targets": list(targets),
                "uri": uri,
                "content_type": content_type,
                "file_size_bytes": file_size_bytes,
            }
        )
        return pid

    async def add_code_change(
        self,
        round_id: int,
        file_name: str,
        uri: str,
        content_type: str,
        file_size_bytes: int,
    ) -> int:
        cid = self._alloc_id()
        self.code_changes.append(
            {
                "id": cid,
                "round_id": round_id,
                "file_name": file_name,
                "uri": uri,
                "content_type": content_type,
                "file_size_bytes": file_size_bytes,
            }
        )
        return cid

    def __enter__(self) -> Self:
        targets = {
            "create_round": self.create_round,
            "mark_session_status": self.mark_session_status,
            "update_history": self.update_history,
            "set_lock": self.set_lock,
            "is_session_blocked": self.is_session_blocked,
            "get_last_status": self.get_last_status,
            "get_pull_requests": self.get_pull_requests,
            "list_emails_with_panel_role": self.list_emails_with_panel_role,
            "add_report": self.add_report,
            "add_compliance_check": self.add_compliance_check,
            "add_terraform_plan": self.add_terraform_plan,
            "add_code_change": self.add_code_change,
        }
        self._patches = [
            patch.object(DatabaseService, name, side_effect=fn)
            for name, fn in targets.items()
        ]
        self._patches.append(
            patch.object(
                NotificationServiceClient, "notify", side_effect=self._record_notify
            )
        )
        for p in self._patches:
            p.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        _ = (exc_type, exc_val, exc_tb)
        for p in reversed(self._patches):
            p.stop()
        self._patches.clear()


class EvalSessionService(SessionService):
    """SessionService subclass that optionally skips filler LLM status/chat calls."""

    def __init__(
        self,
        llm_service: LLMOrchestrationService,
        session_context: SessionContext,
        template_service: TemplateOrchestrationService,
        *,
        skip_status_llm: bool = True,
    ) -> None:
        super().__init__(
            llm_service=llm_service,
            session_context=session_context,
            template_service=template_service,
        )
        self._eval_ctx: SessionContext = session_context
        self._skip_status_llm: bool = skip_status_llm
        self.recorded_statuses: list[Status] = []

    @override
    async def update_status(
        self,
        msg: str,
        status: SessionStatus,
        prompt: Any = None,
        history: History | None = None,
    ) -> str:
        if not self._skip_status_llm:
            result = await super().update_status(
                msg=msg, status=status, prompt=prompt, history=history
            )
            self.recorded_statuses.append(Status(status=status, msg=result))
            return result

        self.recorded_statuses.append(Status(status=status, msg=msg))
        await DatabaseService.mark_session_status(
            session_id=self._eval_ctx.id,
            status=status,
            msg=msg,
            round_id=self._eval_ctx.round_id,
        )
        return msg

    @override
    async def save(self, query: str) -> None:
        if not self._skip_status_llm:
            await super().save(query)
            return
        await DatabaseService.update_history(self._eval_ctx)


class EvalWorkspaceService(IWorkspace):
    """``IWorkspace`` implementation that records ``pin_workspace`` without renaming.

    In production, ``WorkspaceService.pin_workspace`` moves ``ctx.call_dir`` to
    ``/workspaces/<session_id>/pinned``. Keeping ``ctx.call_dir`` in place lets
    post-run evaluators (HCL AST, ``git diff``, LLM judge) inspect the workspace
    directly after ``TerraformCRUDHandler`` finishes.
    """

    def __init__(self, repo_dir: Path) -> None:
        self._repo_dir: Path = repo_dir
        self.pinned: bool = False
        self.pinned_sessions: dict[UUID, Path] = {}

    @override
    async def validate_uri(self, repo_uri: str) -> None:
        _ = repo_uri

    @override
    async def setup_call_dir(
        self,
        session_id: UUID,
        repo_uri: str,
        branch: str,
    ) -> Path:
        _ = (session_id, repo_uri, branch)
        return self._repo_dir

    @override
    def default_branch_clone(self, repo_uri: str) -> AbstractAsyncContextManager[Path]:
        _ = repo_uri

        @asynccontextmanager
        async def _cm() -> AsyncGenerator[Path]:
            yield self._repo_dir

        return _cm()

    @override
    def root_module_dir(self, call_dir: Path, root_module_path: str | None) -> Path:
        if not root_module_path or root_module_path == ".":
            return call_dir
        return (call_dir / root_module_path).resolve()

    @override
    def cleanup(self, call_dir: Path) -> None:
        _ = call_dir

    @override
    def pinned_dir(self, session_id: UUID) -> Path:
        return self.pinned_sessions.get(session_id, self._repo_dir)

    @override
    def pin_workspace(self, session_id: UUID, call_dir: Path) -> None:
        self.pinned = True
        self.pinned_sessions[session_id] = call_dir

    @override
    def discard_pinned(self, session_id: UUID) -> None:
        _ = self.pinned_sessions.pop(session_id, None)

    @override
    def pinned_plan_path(self, session_id: UUID) -> Path | None:
        candidate = (
            self.pinned_dir(session_id) / system_config.paths.session_plan_filename
        )
        return candidate if candidate.is_file() else None


_orchestration_overrides: ContextVar[dict[str, Any]] = ContextVar(
    "eval_orchestration_overrides", default={}
)


@final
class _ContextOrchestrationProxy:
    """Task-isolated proxy for ``system_config.orchestration`` backed by a ``ContextVar``."""

    def __init__(self, orig: Any) -> None:
        self._orig = orig

    def __getattr__(self, name: str) -> Any:
        overrides = _orchestration_overrides.get()
        if name in overrides:
            return overrides[name]
        return getattr(self._orig, name)


@contextmanager
def install_orchestration_proxy() -> Generator[None]:
    """Install a task-local proxy on ``system_config.orchestration`` for concurrent runs."""
    orig: Any = system_config.orchestration
    if isinstance(orig, _ContextOrchestrationProxy):
        yield
        return
    proxy = _ContextOrchestrationProxy(orig)
    object.__setattr__(system_config, "orchestration", proxy)
    try:
        yield
    finally:
        object.__setattr__(system_config, "orchestration", orig)


@contextmanager
def orchestration_override(
    *,
    enable_compliance_checker: bool | None = None,
    max_validation_iteration: int | None = None,
    block_on_high_impact: bool | None = None,
) -> Generator[None]:
    """Temporarily override fields on ``system_config.orchestration``.

    Uses task-local ``ContextVar`` isolation when ``install_orchestration_proxy``
    is active, falling back to direct attribute mutation when called standalone.
    """
    updates: dict[str, Any] = {}
    if enable_compliance_checker is not None:
        updates["enable_compliance_checker"] = enable_compliance_checker
    if max_validation_iteration is not None:
        updates["max_validation_iteration"] = max_validation_iteration
    if block_on_high_impact is not None:
        updates["block_on_high_impact"] = block_on_high_impact

    if not updates:
        yield
        return

    cfg: Any = system_config.orchestration
    if isinstance(cfg, _ContextOrchestrationProxy):
        merged = {**_orchestration_overrides.get(), **updates}
        token = _orchestration_overrides.set(merged)
        try:
            yield
        finally:
            _orchestration_overrides.reset(token)
        return

    previous = {key: getattr(cfg, key) for key in updates}
    try:
        for key, value in updates.items():
            object.__setattr__(cfg, key, value)
        yield
    finally:
        for key, value in previous.items():
            object.__setattr__(cfg, key, value)
