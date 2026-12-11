# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""The notifications client facade's session context.

Covers the context built from the `SessionContext` entity (its facts,
never its inference or chat history) plus the live state read from the
database (status, lock, pull requests), the tolerance to live state that
cannot be read, the deep links (user and admin session with
`http.public_url` set, Langfuse traces with
`telemetry.langfuse_public_url` set), the titled subjects, the
`user_id` always in the context, the system helpers attaching that
context, and the user requests loading the entity by id.
"""

import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

from src.clients.notifications.models.notification_request_severity import (
    NotificationRequestSeverity,
)
from src.domains.dto import PullRequestRef
from src.domains.entities import SessionContext
from src.domains.exceptions import LastStatusError, SessionTerminal
from src.domains.value_objects.provider_scope import ProviderScope
from src.infrastructure.external.notification_service import (
    NotificationServiceClient,
    session_links,
)
from src.shared.config import system_config
from src.shared.constants import OperationType, SessionStatus

_DB = "src.infrastructure.external.notification_service.DatabaseService"
_SESSION_ID = UUID("0f3c1a52-6c1e-4a8e-9a43-3d1f0a4b8c21")
_USER_LINK = f"https://kumoss.example/user/sessions?session={_SESSION_ID}"
_ADMIN_LINK = f"https://kumoss.example/admin?session={_SESSION_ID}"
_TRACES_LINK = (
    "https://langfuse.example/project/kumoss/traces?filter="
    + "isRootObservation%3Bboolean%3B%3B%3D%3Btrue%2C"
    + f"sessionId%3Bstring%3B%3Bcontains%3B{_SESSION_ID}&traceTab=attributes"
)
_PRS = [
    PullRequestRef(provider="GITHUB", url="https://pr/1", number=1),
    PullRequestRef(provider="GITHUB", url="https://pr/2", number=2),
]


def _ctx(
    user_queries: tuple[str, ...] = ("Create a storage account", "Add a container"),
) -> SessionContext:
    return SessionContext(
        id=_SESSION_ID,
        user_id="owner@example.com",
        round_id=2,
        repo_uri="https://github.com/acme/infra.git",
        providers=(ProviderScope("azurerm", "sub-1"), ProviderScope("random")),
        branch_name="main",
        root_module_path="prod",
        operation_type=OperationType.GENERATE,
        history=[{"user": "internal prompt", "assistant": "internal answer"}],
        chat_history=[{"user": "hi", "assistant": "hello"}],
        user_queries=list(user_queries),
        project_identifier="acme-infra",
    )


def _db(
    *,
    status: object = None,
    blocked: object = True,
    prs: object = None,
) -> MagicMock:
    """A DatabaseService double; exception instances are raised."""

    def _mock(value: object) -> AsyncMock:
        if isinstance(value, BaseException):
            return AsyncMock(side_effect=value)
        return AsyncMock(return_value=value)

    db = MagicMock()
    db.get_last_status = _mock(
        MagicMock(status=SessionStatus.FAILED) if status is None else status
    )
    db.is_session_blocked = _mock(blocked)
    db.get_pull_requests = _mock(list(_PRS) if prs is None else prs)
    return db


def _patch_urls(test: unittest.TestCase) -> None:
    for target, attr, value in (
        (system_config.http, "public_url", "https://kumoss.example/"),
        (system_config.telemetry, "langfuse_public_url", "https://langfuse.example/"),
        (system_config.telemetry, "langfuse_project_id", "kumoss"),
    ):
        patcher = patch.object(target, attr, value)
        patcher.start()
        test.addCleanup(patcher.stop)


class TestSessionLinks(unittest.TestCase):
    def setUp(self):
        _patch_urls(self)

    def test_user_admin_and_traces_links(self):
        self.assertEqual(
            session_links(_SESSION_ID),
            [
                ("User session", _USER_LINK),
                ("Admin session", _ADMIN_LINK),
                ("Langfuse traces", _TRACES_LINK),
            ],
        )

    def test_each_link_needs_its_base_url(self):
        with patch.object(system_config.http, "public_url", None):
            self.assertEqual(
                [label for label, _ in session_links(_SESSION_ID)],
                ["Langfuse traces"],
            )
        with patch.object(system_config.telemetry, "langfuse_public_url", None):
            self.assertEqual(
                [label for label, _ in session_links(_SESSION_ID)],
                ["User session", "Admin session"],
            )


class TestSessionContext(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        _patch_urls(self)

    async def _context(self, db: MagicMock):
        with patch(_DB, db):
            return await NotificationServiceClient.session_context(_ctx())

    async def test_context_is_the_entity_facts_plus_live_state(self):
        db = _db()
        context, _ = await self._context(db)
        for getter in (db.get_last_status, db.is_session_blocked, db.get_pull_requests):
            getter.assert_awaited_once_with(_SESSION_ID)
        self.assertEqual(
            context,
            {
                "uuid": str(_SESSION_ID),
                "owner": "owner@example.com",
                "operation": "generate",
                "providers": [
                    {"name": "azurerm", "scope_id": "sub-1"},
                    {"name": "random", "scope_id": None},
                ],
                "repo_uri": "https://github.com/acme/infra.git",
                "branch": "main",
                "root_module_path": "prod",
                "project_identifier": "acme-infra",
                "first_query": "Create a storage account",
                "current_status": "failed",
                "is_blocked": True,
                "pull_requests": ["https://pr/1", "https://pr/2"],
            },
        )

    async def test_histories_never_leak_into_the_context(self):
        context, _ = await self._context(_db())
        rendered = repr(context)
        for secret in ("internal prompt", "internal answer", "hello"):
            self.assertNotIn(secret, rendered)

    async def test_links_open_the_session_and_each_pull_request(self):
        _, links = await self._context(_db())
        self.assertEqual(
            links,
            [
                ("User session", _USER_LINK),
                ("Admin session", _ADMIN_LINK),
                ("Langfuse traces", _TRACES_LINK),
                ("Pull request #1", "https://pr/1"),
                ("Pull request #2", "https://pr/2"),
            ],
        )

    async def test_no_session_links_without_base_urls(self):
        with (
            patch.object(system_config.http, "public_url", None),
            patch.object(system_config.telemetry, "langfuse_public_url", None),
        ):
            _, links = await self._context(_db())
        self.assertEqual(
            [label for label, _ in links], ["Pull request #1", "Pull request #2"]
        )

    async def test_links_are_capped_at_the_contract_limit(self):
        prs = [
            PullRequestRef(provider="GITHUB", url=f"https://pr/{n}", number=n)
            for n in range(40)
        ]
        _, links = await self._context(_db(prs=prs))
        self.assertEqual(len(links), 32)

    async def test_a_session_without_pull_requests_has_none(self):
        context, links = await self._context(
            _db(prs=SessionTerminal("no pull requests", 404))
        )
        self.assertEqual(context["pull_requests"], [])
        self.assertEqual(
            [label for label, _ in links],
            ["User session", "Admin session", "Langfuse traces"],
        )

    async def test_unreadable_live_state_is_sent_as_null(self):
        context, _ = await self._context(
            _db(
                status=LastStatusError("no status", 500),
                blocked=RuntimeError("db down"),
                prs=RuntimeError("db down"),
            )
        )
        self.assertIsNone(context["current_status"])
        self.assertIsNone(context["is_blocked"])
        self.assertEqual(context["pull_requests"], [])
        self.assertEqual(context["uuid"], str(_SESSION_ID))

    async def test_a_session_without_queries_has_no_first_query(self):
        with patch(_DB, _db()):
            context, _ = await NotificationServiceClient.session_context(
                _ctx(user_queries=())
            )
        self.assertIsNone(context["first_query"])


class TestSystemHelpers(unittest.IsolatedAsyncioTestCase):
    async def test_helpers_send_the_context_of_the_entity_they_get(self):
        context = {"uuid": str(_SESSION_ID), "current_status": "failed"}
        links = [("Pull request #1", "https://pr/1")]
        cases = [
            (
                "notify_compliance_failure",
                "iac.compliance.failed",
                NotificationRequestSeverity.WARNING,
                "Compliance Review",
            ),
            (
                "notify_high_impact",
                "iac.impact.high",
                NotificationRequestSeverity.WARNING,
                "High Impact Change",
            ),
            (
                "notify_exception_failure",
                "system.exception.failure",
                NotificationRequestSeverity.ERROR,
                "System Failure",
            ),
            (
                "notify_apply_failure",
                "iac.apply.failure",
                NotificationRequestSeverity.ERROR,
                "Deployment Failure",
            ),
        ]
        for helper, kind, severity, subject in cases:
            with self.subTest(helper=helper):
                ctx = _ctx()
                notify = AsyncMock(return_value=None)
                with (
                    patch.object(
                        NotificationServiceClient,
                        "session_context",
                        AsyncMock(return_value=(dict(context), links)),
                    ) as session_context,
                    patch.object(
                        NotificationServiceClient,
                        "recipients",
                        AsyncMock(return_value=["owner@example.com"]),
                    ) as recipients,
                    patch.object(NotificationServiceClient, "notify", notify),
                ):
                    await getattr(NotificationServiceClient, helper)(ctx, "summary")
                session_context.assert_awaited_once_with(ctx)
                recipients.assert_awaited_once_with("owner@example.com")
                assert notify.await_args is not None
                kwargs = notify.await_args.kwargs
                self.assertEqual(kwargs["kind"], kind)
                self.assertEqual(kwargs["severity"], severity)
                self.assertEqual(kwargs["subject"], subject)
                self.assertEqual(kwargs["body"], "summary")
                self.assertEqual(kwargs["audience"], ["owner@example.com"])
                self.assertEqual(kwargs["links"], links)
                self.assertEqual(
                    kwargs["context"], {**context, "user_id": "owner@example.com"}
                )


class TestUserRequest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        _patch_urls(self)

    async def _send(self, db: MagicMock, **kwargs):
        notify = AsyncMock(return_value=None)
        with (
            patch(_DB, db),
            patch.object(
                NotificationServiceClient,
                "recipients",
                AsyncMock(return_value=["caller@example.com"]),
            ),
            patch.object(NotificationServiceClient, "notify", notify),
        ):
            await NotificationServiceClient.notify_user_request(
                kind="support.contact_team",
                owner_email="caller@example.com",
                summary="help",
                **kwargs,
            )
        assert notify.await_args is not None
        return notify.await_args.kwargs

    async def test_session_request_loads_the_entity_by_id(self):
        db = _db()
        db.get_session_context = AsyncMock(return_value=_ctx())
        kwargs = await self._send(
            db, session_id=_SESSION_ID, context={"trigger": "manual"}
        )
        db.get_session_context.assert_awaited_once_with(_SESSION_ID)
        self.assertEqual(kwargs["context"]["project_identifier"], "acme-infra")
        self.assertEqual(kwargs["context"]["trigger"], "manual")
        self.assertEqual(kwargs["context"]["owner"], "owner@example.com")
        self.assertEqual(kwargs["context"]["user_id"], "caller@example.com")
        self.assertEqual(kwargs["audience"], ["caller@example.com"])
        self.assertEqual(kwargs["subject"], "Contact Request")

    async def test_unloadable_session_still_notifies_with_its_id(self):
        db = _db()
        db.get_session_context = AsyncMock(
            side_effect=SessionTerminal("no workspace", 404)
        )
        kwargs = await self._send(
            db, session_id=_SESSION_ID, context={"trigger": "manual"}
        )
        self.assertEqual(
            kwargs["context"],
            {
                "trigger": "manual",
                "uuid": str(_SESSION_ID),
                "user_id": "caller@example.com",
            },
        )
        self.assertEqual(
            kwargs["links"],
            [
                ("User session", _USER_LINK),
                ("Admin session", _ADMIN_LINK),
                ("Langfuse traces", _TRACES_LINK),
            ],
        )
        self.assertEqual(kwargs["subject"], "Contact Request")

    async def test_raw_request_touches_no_session(self):
        db = _db()
        db.get_session_context = AsyncMock()
        kwargs = await self._send(db, session_id=None)
        db.get_session_context.assert_not_awaited()
        self.assertEqual(kwargs["context"], {"user_id": "caller@example.com"})
        self.assertIsNone(kwargs["links"])
        self.assertEqual(kwargs["subject"], "Contact Request")

    async def test_unknown_kind_is_its_own_title(self):
        db = _db()
        notify = AsyncMock(return_value=None)
        with (
            patch(_DB, db),
            patch.object(
                NotificationServiceClient, "recipients", AsyncMock(return_value=[])
            ),
            patch.object(NotificationServiceClient, "notify", notify),
        ):
            await NotificationServiceClient.notify_user_request(
                session_id=None, kind="custom.event", owner_email=None, summary="x"
            )
        assert notify.await_args is not None
        self.assertEqual(notify.await_args.kwargs["subject"], "custom.event")
