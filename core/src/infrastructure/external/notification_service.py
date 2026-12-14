# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Notifications service client used by core.

Wraps the generated `src.clients.notifications` HTTP client behind a
small, async-friendly facade. Mirrors the pattern used by
`MappingServiceClient`: read endpoint+token from system_config and
construct a fresh `AuthenticatedClient` per call.

Nothing in this module raises. A notification is a side effect of a
session, never a reason for it to fail: every entry point logs a warning
and returns `None` when the service is disabled, unreachable, or rejects
the request.

The semantic helpers (`notify_compliance_failure`, ...) own one `kind`
string each so kind strings stay centralized here. `kind` stays the
dotted routing key; the subject is the kind's human title (`TITLES`).
They take the pipeline's `SessionContext`; `session_context` turns it,
plus the session's live state read from the database (status, lock,
pull requests), into the contract's free-form `context` and deep links
to the session (user view, admin view, Langfuse traces) and its pull
requests. The context always carries the `user_id` the notification is
about. The audience is the owner plus every user holding a panel role
of editor or above.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

import httpx

from src.clients.notifications.api.notify import notify as notify_op
from src.clients.notifications.client import AuthenticatedClient
from src.clients.notifications.models.link import Link
from src.clients.notifications.models.notification_accepted import (
    NotificationAccepted,
)
from src.clients.notifications.models.notification_request import NotificationRequest
from src.clients.notifications.models.notification_request_context import (
    NotificationRequestContext,
)
from src.clients.notifications.models.notification_request_severity import (
    NotificationRequestSeverity,
)
from src.clients.notifications.types import UNSET
from src.domains.dto import PullRequestRef
from src.domains.entities import SessionContext
from src.domains.exceptions import LastStatusError, SessionTerminal
from src.domains.services.database_service import DatabaseService
from src.domains.services.user_service import UserService
from src.shared.config import system_config
from src.shared.constants import PanelRole
from src.shared.logger import logging

# Notification title (the request's `subject`) of each known kind. An
# unknown kind (a client may send any) is its own title.
TITLES: dict[str, str] = {
    "iac.compliance.failed": "Compliance Review",
    "iac.impact.high": "High Impact Change",
    "system.exception.failure": "System Failure",
    "iac.apply.failure": "Deployment Failure",
    "support.user_question": "User Question",
    "support.contact_team": "Contact Request",
}


def title(kind: str) -> str:
    """The notification title of `kind`, capped at the contract's 256."""
    return TITLES.get(kind, kind)[:256]


def session_links(session_id: UUID | str) -> list[tuple[str, str]]:
    """Deep links to a session: user view, admin view, Langfuse traces.

    The first two need `http.public_url`, the traces link
    `telemetry.langfuse_public_url`; each is dropped when its base URL is
    unset.
    """
    links: list[tuple[str, str]] = []
    public_url = system_config.http.public_url
    if public_url:
        base = public_url.rstrip("/")
        links.append(("User session", f"{base}/user/sessions?session={session_id}"))
        links.append(("Admin session", f"{base}/admin?session={session_id}"))
    telemetry = system_config.telemetry
    if telemetry.langfuse_public_url:
        filters = [
            "isRootObservation;boolean;;=;true",
            f"sessionId;string;;contains;{session_id}",
        ]
        query = urlencode({"filter": ",".join(filters), "traceTab": "attributes"})
        links.append(
            (
                "Langfuse traces",
                f"{telemetry.langfuse_public_url.rstrip('/')}"
                + f"/project/{telemetry.langfuse_project_id}/traces?{query}",
            )
        )
    return links


class NotificationServiceClient:
    """Stateless static client for the notifications service."""

    @staticmethod
    async def recipients(owner_email: str | None) -> list[str]:
        """Panel editors and above, plus the session owner, deduplicated.

        Falls back to the owner alone when the users store cannot be read
        so a notification still goes out.
        """
        try:
            staff = await UserService.emails_with_panel_role(PanelRole.EDITOR)
        except Exception as e:
            logging.warning(f"Failed to resolve notification recipients: {e}")
            staff = []
        return sorted({*staff, *([owner_email] if owner_email else [])})

    @staticmethod
    async def session_context(
        ctx: SessionContext,
    ) -> tuple[dict[str, Any], list[tuple[str, str]]]:
        """The session's context and links.

        The context is the `SessionContext` entity's facts — never its
        inference or chat history — plus the session's live state read
        from the database: current status, lock, and the url of every
        pull request opened in it. A piece of live state that cannot be
        read is sent as null (empty for the pull requests) so the
        notification still goes out. The links are the session's deep
        links (`session_links`) and one per pull request.
        """
        status, blocked, prs = await asyncio.gather(
            DatabaseService.get_last_status(ctx.id),
            DatabaseService.is_session_blocked(ctx.id),
            DatabaseService.get_pull_requests(ctx.id),
            return_exceptions=True,
        )
        for what, result in (("status", status), ("lock", blocked)):
            if isinstance(result, BaseException) and not isinstance(
                result, LastStatusError
            ):
                logging.warning(f"Failed to read {what} of session {ctx.id}: {result}")
        # A session without pull requests answers 404: that is no failure.
        if isinstance(prs, BaseException) and not isinstance(prs, SessionTerminal):
            logging.warning(f"Failed to read pull requests of session {ctx.id}: {prs}")
        pull_requests: list[PullRequestRef] = (
            [] if isinstance(prs, BaseException) else prs
        )

        queries = ctx.history.user_queries
        context: dict[str, Any] = {
            "uuid": str(ctx.id),
            "owner": ctx.user_id,
            "operation": ctx.operation.value,
            "providers": [
                {"name": p.provider, "scope_id": p.scope_id} for p in ctx.providers
            ],
            "repo_uri": ctx.repo_uri,
            "branch": ctx.branch_name,
            "root_module_path": ctx.root_module_path,
            "project_identifier": ctx.project_identifier,
            "first_query": queries[0] if queries else None,
            "current_status": None
            if isinstance(status, BaseException)
            else status.status.value,
            "is_blocked": None if isinstance(blocked, BaseException) else blocked,
            "pull_requests": [pr.url for pr in pull_requests],
        }

        links = session_links(ctx.id)
        links.extend((f"Pull request #{pr.number}", pr.url) for pr in pull_requests)
        # The contract caps `links` at 32; past it the whole request is refused.
        return context, links[:32]

    @staticmethod
    async def notify_session(
        *,
        kind: str,
        severity: NotificationRequestSeverity,
        body: str,
        ctx: SessionContext,
        owner_email: str | None,
        extra_context: dict[str, Any] | None = None,
    ) -> UUID | None:
        """`notify` with the session's full context and links attached.

        `extra_context` is merged under the session's fields: on a key
        clash the session wins. `user_id` is `owner_email`: the user the
        notification is about (the session owner for the pipeline, the
        caller for a user request).
        """
        context, links = await NotificationServiceClient.session_context(ctx)
        return await NotificationServiceClient.notify(
            kind=kind,
            severity=severity,
            subject=title(kind),
            body=body,
            audience=await NotificationServiceClient.recipients(owner_email),
            links=links or None,
            context={**(extra_context or {}), **context, "user_id": owner_email},
        )

    @staticmethod
    async def notify(
        *,
        kind: str,
        severity: NotificationRequestSeverity,
        subject: str,
        body: str,
        audience: list[str],
        links: list[tuple[str, str]] | None = None,
        context: dict[str, Any] | None = None,
    ) -> UUID | None:
        """Submit a notification; return its delivery id, or None.

        `links` are `(label, url)` pairs. Returns None without raising when
        the service is disabled or unconfigured, times out, is unreachable,
        or answers with anything but an acceptance.
        """
        cfg = system_config.services.notifications
        if not cfg.enabled or not cfg.endpoint:
            return None

        ctx = UNSET
        if context:
            ctx = NotificationRequestContext()
            ctx.additional_properties = dict(context)
        request = NotificationRequest(
            kind=kind,
            severity=severity,
            subject=subject,
            body=body,
            audience=audience,
            links=[Link(label=label, url=url) for label, url in links]
            if links
            else UNSET,
            context=ctx,
        )
        client = AuthenticatedClient(
            base_url=cfg.endpoint,
            token=cfg.token,
            timeout=httpx.Timeout(cfg.timeout),
        )
        try:
            async with client as c:
                response = await notify_op.asyncio(client=c, body=request)
        except Exception as e:
            logging.warning(f"Failed to send '{kind}' notification ({subject}): {e}")
            return None

        if isinstance(response, NotificationAccepted):
            return response.delivery_id
        logging.warning(
            f"Notifications service rejected '{kind}' ({subject}): {response!r}"
        )
        return None

    @staticmethod
    async def notify_compliance_failure(ctx: SessionContext, summary: str) -> None:
        _ = await NotificationServiceClient.notify_session(
            kind="iac.compliance.failed",
            severity=NotificationRequestSeverity.WARNING,
            body=summary,
            ctx=ctx,
            owner_email=ctx.user_id,
        )

    @staticmethod
    async def notify_high_impact(ctx: SessionContext, summary: str) -> None:
        _ = await NotificationServiceClient.notify_session(
            kind="iac.impact.high",
            severity=NotificationRequestSeverity.WARNING,
            body=summary,
            ctx=ctx,
            owner_email=ctx.user_id,
        )

    @staticmethod
    async def notify_exception_failure(ctx: SessionContext, summary: str) -> None:
        _ = await NotificationServiceClient.notify_session(
            kind="system.exception.failure",
            severity=NotificationRequestSeverity.ERROR,
            body=summary,
            ctx=ctx,
            owner_email=ctx.user_id,
        )

    @staticmethod
    async def notify_apply_failure(ctx: SessionContext, summary: str) -> None:
        _ = await NotificationServiceClient.notify_session(
            kind="iac.apply.failure",
            severity=NotificationRequestSeverity.ERROR,
            body=summary,
            ctx=ctx,
            owner_email=ctx.user_id,
        )

    @staticmethod
    async def notify_user_request(
        session_id: UUID | None,
        kind: str,
        owner_email: str | None,
        summary: str,
        context: dict[str, Any] | None = None,
    ) -> UUID | None:
        """A user-originated notification; return its delivery id, or None.

        With a `session_id` the session's `SessionContext` is loaded and
        its full context and links attached (`notify_session`); when it
        cannot be loaded the notification still goes out carrying the
        bare id and the session's deep links. Without a `session_id` it is
        a raw notification. `context` carries the caller's event-specific
        extras; `user_id` (the caller) is always added.
        """
        extras = dict(context or {})
        links: list[tuple[str, str]] = []
        if session_id:
            try:
                ctx = await DatabaseService.get_session_context(session_id)
            except Exception as e:
                logging.warning(f"Failed to load context for session {session_id}: {e}")
                extras["uuid"] = str(session_id)
                links = session_links(session_id)
            else:
                return await NotificationServiceClient.notify_session(
                    kind=kind,
                    severity=NotificationRequestSeverity.INFO,
                    body=summary,
                    ctx=ctx,
                    owner_email=owner_email,
                    extra_context=extras,
                )
        return await NotificationServiceClient.notify(
            kind=kind,
            severity=NotificationRequestSeverity.INFO,
            subject=title(kind),
            body=summary,
            audience=await NotificationServiceClient.recipients(owner_email),
            links=links or None,
            context={**extras, "user_id": owner_email},
        )
