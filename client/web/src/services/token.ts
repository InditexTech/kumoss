// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

/** Fired on window whenever an API call is rejected with 401. */
export const UNAUTHORIZED_EVENT = "kumoss:unauthorized";

type AccessTokenProvider = () =>
  | string
  | null
  | undefined
  | Promise<string | null | undefined>;

let provider: AccessTokenProvider | null = null;

/** Registered once by the auth layer; null when auth is disabled. */
export function setAccessTokenProvider(fn: AccessTokenProvider | null): void {
  provider = fn;
}

/** Current bearer token, or null when auth is disabled / signed out.
 *  Async because the auth layer refreshes a stale token before handing
 *  it out. */
export async function getAccessToken(): Promise<string | null> {
  return (await provider?.()) ?? null;
}
