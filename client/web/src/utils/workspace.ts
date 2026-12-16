// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

export function extractProjectName(workspaceUri: string): string {
  const segments = workspaceUri.replace(/\/+$/, "").split("/");
  return segments[segments.length - 1] || workspaceUri;
}

export function stripCredentials(uri: string): string {
  try {
    const url = new URL(uri);
    url.username = "";
    url.password = "";
    return url.href;
  } catch {
    return uri;
  }
}
