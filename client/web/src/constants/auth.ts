// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

export const AUTH = {
  /** A token with fewer seconds left than this is refreshed before use. */
  renewSkewSeconds: 30,
  /** No second automatic IdP redirect within this window — stops a loop
   *  when the IdP returns a token the backend keeps rejecting. */
  reauthCooldownMs: 60_000,
  reauthStorageKey: "kumoss:reauth-at",
} as const;
