# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Tests for POST /v1/notifications (browser → core → notifications service).

The caller is injected through the auth dependency override; the facade
and the session access check are mocked so only the route's own
behaviour (validation, server-derived subject/audience/context, status
mapping) is under test.
"""

import os
import unittest
from dataclasses import replace
from typing import Any
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.api.deps import get_current_user
from src.clients.notifications.models.notification_request_severity import (
    NotificationRequestSeverity,
)
from src.domains.entities import User
from src.main import app
from src.shared.config import system_config
from src.shared.config.system_config import ServiceConfig
from src.shared.constants import OperationRole

_NOTIFY = "src.api.v1.notifications.NotificationServiceClient.notify"
_RECIPIENTS = "src.api.v1.notifications.NotificationServiceClient.recipients"
_SESSION_CONTEXT = "src.api.v1.notifications.NotificationServiceClient.session_context"
_ACCESS = "src.api.v1.notifications.assert_session_access"
_LOAD_SESSION = (
    "src.infrastructure.external.notification_service."
    "DatabaseService.get_session_context"
)
_SESSION_ID = UUID("0f3c1a52-6c1e-4a8e-9a43-3d1f0a4b8c21")
_SESSION = {"uuid": str(_SESSION_ID), "current_status": "FAILED"}
_SESSION_LINKS = [
    ("Open session", f"https://kumoss.example/home/results/{_SESSION_ID}")
]
_DELIVERY_ID = UUID("8b5df7d0-c3dd-4db4-a93e-fdd5973be524")
_RECIPIENT_LIST = ["ops@example.com", "someone@example.com"]

_CALLER = User(
    id=7,
    issuer="urn:test",
    subject="sub-7",
    email="someone@example.com",
    display_name="Someone",
    operation_role=OperationRole.DEVELOPER,
    panel_role=None,
    created_at=datetime.now(UTC),
)


def _payload(**overrides):
    body = {
        "kind": "support.user_question",
        "body": "How do I import an existing resource group?",
    }
    body.update(overrides)
    return body


def _kwargs(mock: AsyncMock) -> dict[str, Any]:
    assert mock.await_args is not None
    return dict(mock.await_args.kwargs)


class TestSubmitNotification(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_current_user] = lambda: _CALLER
        self.client = TestClient(app)
        cfg = ServiceConfig(
            enabled=True,
            endpoint="http://notifications:8080",
            token_env="TEST_NOTIF_TOKEN",
        )
        self._patches = [
            patch.dict(os.environ, {"TEST_NOTIF_TOKEN": "t0k3n"}),
            patch.object(system_config.services, "notifications", cfg),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        app.dependency_overrides.clear()

    def _post(self, notify=None, recipients=None, access=None, **overrides):
        notify = notify or AsyncMock(return_value=_DELIVERY_ID)
        recipients = recipients or AsyncMock(return_value=list(_RECIPIENT_LIST))
        self.access = access or AsyncMock(return_value=None)
        self.session_context = AsyncMock(return_value=(dict(_SESSION), _SESSION_LINKS))
        self.entity = MagicMock(name="SessionContext")
        self.load_session = AsyncMock(return_value=self.entity)
        with (
            patch(_NOTIFY, notify),
            patch(_RECIPIENTS, recipients),
            patch(_ACCESS, self.access),
            patch(_SESSION_CONTEXT, self.session_context),
            patch(_LOAD_SESSION, self.load_session),
        ):
            resp = self.client.post("/v1/notifications", json=_payload(**overrides))
        return resp, notify, recipients

    def test_accepted_returns_202_with_delivery_id(self):
        resp, _, _ = self._post()
        self.assertEqual(resp.status_code, 202, resp.text)
        self.assertEqual(resp.json(), {"delivery_id": str(_DELIVERY_ID)})

    def test_audience_is_derived_from_the_caller(self):
        _, notify, recipients = self._post()
        recipients.assert_awaited_once_with("someone@example.com")
        self.assertEqual(_kwargs(notify)["audience"], _RECIPIENT_LIST)

    def test_client_supplied_audience_is_rejected(self):
        resp, notify, _ = self._post(audience=["anyone@example.com"])
        self.assertEqual(resp.status_code, 422)
        notify.assert_not_awaited()

    def test_raw_notification_carries_only_client_extras(self):
        resp, notify, _ = self._post(context={"trigger": "manual"})
        self.assertEqual(resp.status_code, 202, resp.text)
        kwargs = _kwargs(notify)
        self.assertEqual(kwargs["kind"], "support.user_question")
        self.assertEqual(kwargs["severity"], NotificationRequestSeverity.INFO)
        self.assertEqual(
            kwargs["subject"], "support.user_question from someone@example.com"
        )
        self.assertEqual(kwargs["body"], "How do I import an existing resource group?")
        self.assertIsNone(kwargs.get("links"))
        self.assertEqual(kwargs["context"], {"trigger": "manual"})
        self.access.assert_not_awaited()
        self.load_session.assert_not_awaited()
        self.session_context.assert_not_awaited()

    def test_raw_notification_without_extras_sends_no_context(self):
        _, notify, _ = self._post()
        self.assertIsNone(_kwargs(notify)["context"])

    def test_user_notifications_are_info(self):
        _, notify, _ = self._post()
        self.assertEqual(_kwargs(notify)["severity"], NotificationRequestSeverity.INFO)

    def test_session_context_is_fetched_server_side(self):
        resp, notify, recipients = self._post(
            session_id=str(_SESSION_ID), context={"trigger": "automatic"}
        )
        self.assertEqual(resp.status_code, 202, resp.text)
        self.access.assert_awaited_once_with(_CALLER, _SESSION_ID, write=False)
        self.load_session.assert_awaited_once_with(_SESSION_ID)
        self.session_context.assert_awaited_once_with(self.entity)
        recipients.assert_awaited_once_with("someone@example.com")
        kwargs = _kwargs(notify)
        self.assertEqual(kwargs["severity"], NotificationRequestSeverity.INFO)
        self.assertEqual(
            kwargs["subject"],
            f"support.user_question from someone@example.com – session {_SESSION_ID}",
        )
        self.assertEqual(kwargs["links"], _SESSION_LINKS)
        self.assertEqual(kwargs["context"], {"trigger": "automatic", **_SESSION})

    def test_session_fields_override_client_extras(self):
        _, notify, _ = self._post(
            session_id=str(_SESSION_ID),
            context={
                "uuid": "forged",
                "current_status": "COMPLETED",
                "trigger": "manual",
            },
        )
        context = _kwargs(notify)["context"]
        self.assertEqual(context["uuid"], str(_SESSION_ID))
        self.assertEqual(context["current_status"], "FAILED")
        self.assertEqual(context["trigger"], "manual")

    def test_caller_without_email_is_named_unknown(self):
        app.dependency_overrides[get_current_user] = lambda: replace(
            _CALLER, email=None
        )
        _, notify, recipients = self._post()
        self.assertEqual(
            _kwargs(notify)["subject"], "support.user_question from unknown user"
        )
        recipients.assert_awaited_once_with(None)

    def test_subject_is_capped_at_the_contract_limit(self):
        long_email = f"{'a' * 200}@example.com"
        app.dependency_overrides[get_current_user] = lambda: replace(
            _CALLER, email=long_email
        )
        _, notify, _ = self._post(kind="k" * 128, session_id=str(_SESSION_ID))
        self.assertEqual(len(_kwargs(notify)["subject"]), 256)

    def test_session_without_read_access_is_refused(self):
        resp, notify, _ = self._post(
            session_id=str(_SESSION_ID),
            access=AsyncMock(side_effect=HTTPException(403, "Not the session owner")),
        )
        self.assertEqual(resp.status_code, 403)
        notify.assert_not_awaited()
        self.load_session.assert_not_awaited()

    def test_invalid_session_id_returns_422(self):
        resp, notify, _ = self._post(session_id="not-a-uuid")
        self.assertEqual(resp.status_code, 422)
        notify.assert_not_awaited()

    def test_client_supplied_subject_and_links_are_rejected(self):
        for field, value in (
            ("subject", "Forged"),
            ("links", [{"label": "x", "url": "https://evil.example"}]),
        ):
            with self.subTest(field=field):
                resp, notify, _ = self._post(**{field: value})
                self.assertEqual(resp.status_code, 422)
                notify.assert_not_awaited()

    def test_not_delivered_returns_502(self):
        resp, _, _ = self._post(notify=AsyncMock(return_value=None))
        self.assertEqual(resp.status_code, 502)
        self.assertIn("not delivered", resp.json()["detail"])

    def test_disabled_service_returns_503_without_calling_it(self):
        with patch.object(
            system_config.services, "notifications", ServiceConfig(enabled=False)
        ):
            resp, notify, _ = self._post()
        self.assertEqual(resp.status_code, 503)
        notify.assert_not_awaited()

    def test_client_supplied_severity_is_rejected(self):
        resp, notify, _ = self._post(severity="critical")
        self.assertEqual(resp.status_code, 422)
        notify.assert_not_awaited()

    def test_unknown_field_rejected(self):
        resp, notify, _ = self._post(channel="#ops")
        self.assertEqual(resp.status_code, 422)
        notify.assert_not_awaited()

    def test_requires_authentication(self):
        app.dependency_overrides.clear()
        with patch("src.api.deps._oidc_enabled", return_value=True):
            resp, notify, _ = self._post()
        self.assertEqual(resp.status_code, 401, resp.text)
        notify.assert_not_awaited()
