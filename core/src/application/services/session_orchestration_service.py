# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from datetime import datetime, timezone
from uuid import UUID, uuid4

from src.application.iac_requests import (
    BaseIacRequest,
    DriftRequest,
    GenerateRequest,
    SessionRequest,
)
from src.domains.entities import SessionContext
from src.domains.services.database_service import DatabaseService
from src.shared.constants import OperationType


class SessionOrchestrationService:
    """Resolves an incoming request into an in-flight SessionContext.

    Caller MUST pair `resolve(...)` with `release(session_id)` in a
    try/finally to clear the in_flight flag.
    """

    def __new_branch_name(self) -> str:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
        return f"Kumoss/{ts}"

    async def resolve(
        self,
        request: BaseIacRequest | SessionRequest,
        operation: OperationType | None = None,
        user_pk: int | None = None,
    ) -> SessionContext:
        if (
            isinstance(request, BaseIacRequest)
            and request.session_id is None
            and operation is not None
            and user_pk is not None
        ):
            return await self._create(request, operation, user_pk)
        return await self._load(request)

    async def _create(
        self,
        request: GenerateRequest | DriftRequest,
        operation: OperationType,
        user_pk: int,
    ) -> SessionContext:
        sid = uuid4()
        _ = await DatabaseService.create_session(
            session_id=sid,
            user_pk=user_pk,
            operation=operation,
            repo_uri=request.repo_uri,
            branch_name=self.__new_branch_name(),
            query=request.q,
            # Optional on the request, where it defaults to the repository
            # root: stored as ".", the spelling the root-module detector uses.
            root_module_path=request.root_module_path or ".",
            project_identifier=request.project_identifier,
        )
        return await DatabaseService.get_session_context(sid)

    async def _load(self, request: BaseIacRequest | SessionRequest) -> SessionContext:
        return await DatabaseService.get_session_context(request.session_id)

    async def acquire(self, session_id: UUID) -> None:
        _ = await DatabaseService.acquire_in_flight(session_id)

    async def open_round(
        self, ctx: SessionContext, query: str, first_call: bool
    ) -> None:
        """Open the round this call runs in and point `ctx` at it.

        A first call runs in the round `create_session` already opened; any
        later call opens a new one. Either way the round has recorded its
        `started` status by the time this returns. Call it only while
        holding the session's in-flight flag (see `acquire`): round
        numbering relies on it.
        """
        if not first_call:
            ctx.set_round(await DatabaseService.open_round(ctx.id, query))
        ctx.history.add_user_query(query)

    async def release(self, session_id: UUID) -> None:
        _ = await DatabaseService.release_in_flight(session_id)
