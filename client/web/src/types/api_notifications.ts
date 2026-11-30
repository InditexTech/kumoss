// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

/**
 * Body of `POST /v1/notifications`. The core builds the subject, the
 * audience and, from `session_id`, the session's context and links; the
 * client only describes the event and the message.
 */
export interface Notification {
  kind: string;
  body: string;
  /** Session the notification is about; omit/null for a raw notification. */
  session_id?: string | null;
  /** Event-specific extras only the browser knows (e.g. the trigger). */
  context?: { [key: string]: unknown };
}

export interface NotificationAccepted {
  delivery_id: string;
}
