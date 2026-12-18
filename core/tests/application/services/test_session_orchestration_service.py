# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

import unittest
from uuid import uuid4

from src.application.iac_requests import GenerateRequest
from src.application.services.session_orchestration_service import (
    SessionOrchestrationService,
)
from src.domains.services.database_service import DatabaseService
from src.infrastructure.database.database import db
from src.infrastructure.database.models import Base, User
from src.infrastructure.redis import redis_client
from src.shared.constants import OperationType, SessionStatus


class TestSessionOrchestration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await db.initialize()
        await redis_client.initialize()
        async with db.session_manager.engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        user = await db.create(
            User,
            issuer="urn:test",
            subject=f"sub-{uuid4().hex[:8]}",
            email=f"alice-{uuid4().hex[:8]}@example.com",
        )
        self.user_pk = user.id
        self.svc = SessionOrchestrationService()

    async def asyncTearDown(self):
        await redis_client.close()
        await db.close()

    def _first_request(self, **overrides) -> GenerateRequest:
        payload = {
            "repo_uri": "https://example.com/foo.git",
            "root_module_path": "infra",
            "q": "hi",
        }
        payload.update(overrides)
        return GenerateRequest(**payload)

    async def test_first_call_creates_session_for_the_caller(self):
        ctx = await self.svc.resolve(
            self._first_request(), OperationType.GENERATE, self.user_pk
        )
        self.assertEqual(ctx.repo_uri, "https://example.com/foo.git")
        # Providers come from the manifest at setup, not from the request.
        self.assertEqual(ctx.providers, ())
        self.assertTrue(ctx.branch_name.startswith("Kumoss/"))
        owner = await DatabaseService.get_session_owner(ctx.id)
        self.assertEqual(owner, self.user_pk)

    async def test_iteration_call_loads_the_session(self):
        ctx1 = await self.svc.resolve(
            self._first_request(), OperationType.GENERATE, self.user_pk
        )
        iter_req = GenerateRequest(session_id=str(ctx1.id), q="iterate")
        ctx2 = await self.svc.resolve(iter_req)
        self.assertEqual(ctx2.id, ctx1.id)
        self.assertEqual(ctx2.repo_uri, "https://example.com/foo.git")
        self.assertEqual(ctx2.branch_name, ctx1.branch_name)

    async def test_root_module_path_persisted_and_loaded(self):
        ctx1 = await self.svc.resolve(
            self._first_request(root_module_path="environments/dev"),
            OperationType.GENERATE,
            self.user_pk,
        )
        self.assertEqual(ctx1.root_module_path, "environments/dev")

        iter_req = GenerateRequest(session_id=str(ctx1.id), q="iterate")
        ctx2 = await self.svc.resolve(iter_req)
        self.assertEqual(ctx2.root_module_path, "environments/dev")

    async def test_project_identifier_persisted_and_loaded(self):
        ctx1 = await self.svc.resolve(
            self._first_request(project_identifier="sistemas-kumoss-rsg-esc1-dev"),
            OperationType.GENERATE,
            self.user_pk,
        )
        self.assertEqual(ctx1.project_identifier, "sistemas-kumoss-rsg-esc1-dev")

        iter_req = GenerateRequest(session_id=str(ctx1.id), q="iterate")
        ctx2 = await self.svc.resolve(iter_req)
        self.assertEqual(ctx2.project_identifier, "sistemas-kumoss-rsg-esc1-dev")

    async def test_a_session_named_by_its_url_has_no_project_identifier(self):
        ctx = await self.svc.resolve(
            self._first_request(project_identifier="https://example.com/foo.git"),
            OperationType.GENERATE,
            self.user_pk,
        )
        self.assertIsNone(ctx.project_identifier)

    async def test_an_omitted_root_module_path_is_the_repository_root(self):
        for omitted in (None, ""):
            ctx = await self.svc.resolve(
                self._first_request(root_module_path=omitted),
                OperationType.GENERATE,
                self.user_pk,
            )
            self.assertEqual(ctx.root_module_path, ".")

    async def test_a_first_call_runs_in_the_round_create_session_opened(self):
        ctx = await self.svc.resolve(
            self._first_request(q="add a vnet"), OperationType.GENERATE, self.user_pk
        )
        opened = ctx.round_id

        await self.svc.open_round(ctx, "add a vnet", first_call=True)

        self.assertEqual(ctx.round_id, opened)
        detail = await DatabaseService.get_session_detail(ctx.id)
        self.assertEqual([r.number for r in detail.rounds], [1])
        self.assertEqual(ctx.history.user_queries, ("add a vnet",))

    async def test_a_later_call_opens_a_started_round_and_points_ctx_at_it(self):
        ctx1 = await self.svc.resolve(
            self._first_request(q="add a vnet"), OperationType.GENERATE, self.user_pk
        )
        await DatabaseService.mark_completed(ctx1.id, "done")
        ctx2 = await self.svc.resolve(
            GenerateRequest(session_id=str(ctx1.id), q="and a subnet")
        )

        await self.svc.open_round(ctx2, "and a subnet", first_call=False)

        detail = await DatabaseService.get_session_detail(ctx2.id)
        self.assertEqual([r.number for r in detail.rounds], [1, 2])
        self.assertEqual(ctx2.round_id, detail.rounds[1].id)
        self.assertEqual(
            [st.status for st in detail.rounds[1].statuses], [SessionStatus.STARTED]
        )
        self.assertIs(
            (await DatabaseService.get_last_status(ctx2.id)).status,
            SessionStatus.STARTED,
        )
        self.assertIn("and a subnet", ctx2.history.user_queries)
