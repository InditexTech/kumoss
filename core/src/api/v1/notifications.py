# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""User-originated notifications.

Lets the web client submit a notification (today: the support request
typed into the header's chat-bubble modal and the "Contact team" button)
that the core forwards to the notifications service defined in
`contracts/openapi/notifications.v1.yaml`.

The client sends only the event (`kind`), the message (`body`),
optional event-specific extras, and optionally the session the
notification is about. The core builds the rest so the browser neither
holds nor can forge it:

- the subject: the kind's title (e.g. "User Question");
- the audience: panel editors and above plus the caller;
- the caller as the context's `user_id`;
- with a `session_id`: the session's full context and links, read from
  the database after checking the caller may read the session;
- without one: a raw notification carrying only the client's extras.

The caller must be authenticated; any signed-in user may notify. Unlike
the pipeline's best-effort notifications, this route tells the caller
when nothing was delivered.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from src.api.deps import assert_session_access, get_current_user
from src.api.dtos import NotificationAcceptedResponse, SubmitNotificationRequest
from src.domains.entities import User
from src.infrastructure.external.notification_service import NotificationServiceClient
from src.shared.config.system_config import system_config

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.post(
    path="",
    status_code=202,
    response_model=NotificationAcceptedResponse,
    summary="Submit a notification for delivery through the notifications service.",
    responses={
        202: {"description": "Notification accepted by the notifications service."},
        403: {"description": "The caller may not read the given session."},
        404: {"description": "Unknown session."},
        502: {"description": "The notifications service did not deliver it."},
        503: {"description": "The notifications service is disabled."},
    },
)
async def submit_notification(
    notification: SubmitNotificationRequest,
    user: Annotated[User, Depends(get_current_user)],
) -> NotificationAcceptedResponse:
    if not system_config.services.notifications.enabled:
        raise HTTPException(status_code=503, detail="Notifications are disabled.")
    if notification.session_id:
        await assert_session_access(user, notification.session_id, write=False)

    delivery_id = await NotificationServiceClient.notify_user_request(
        session_id=notification.session_id,
        kind=notification.kind,
        owner_email=user.email,
        summary=notification.body,
        context=notification.context or None,
    )

    if delivery_id is None:
        raise HTTPException(status_code=502, detail="Notification was not delivered.")
    return NotificationAcceptedResponse(delivery_id=delivery_id)
