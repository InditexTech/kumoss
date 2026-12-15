// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

/** Official documentation, used when `VITE_DOCUMENTATION_URL` is unset. */
export const DEFAULT_DOCUMENTATION_URL = "https://inditextech.github.io/kumoss/";

export interface DocumentationLink {
  url: string;
  /** Blank → the built-in icon. */
  iconUrl: string;
}

const isHttpUrl = (value: string) => /^https?:\/\//i.test(value);

/**
 * Header documentation button, configured when the bundle is built:
 *
 * - `VITE_DOCUMENTATION_URL`: target. Unset → the official documentation;
 *   set to an empty string → the button is hidden. Must be an http(s) URL.
 * - `VITE_DOCUMENTATION_ICON_URL`: image drawn instead of the built-in
 *   icon, an http(s) URL or a same-origin path starting with `/`.
 *
 * Vite inlines the values into the bundle, so changing them needs a new
 * build (`docker compose build proxy`). Anything that is not http(s) is
 * dropped so a `javascript:` value can never reach an href. Returns `null`
 * when there is nothing to show.
 */
export function documentationLink(): DocumentationLink | null {
  const url = (import.meta.env.VITE_DOCUMENTATION_URL ?? DEFAULT_DOCUMENTATION_URL).trim();
  if (!isHttpUrl(url)) return null;
  const icon = (import.meta.env.VITE_DOCUMENTATION_ICON_URL ?? "").trim();
  const iconOk =
    isHttpUrl(icon) ||
    (icon.startsWith("/") &&
      !icon.startsWith("//") &&
      !["\\", "\t", "\n", "\r"].some((character) => icon.includes(character)));
  return { url, iconUrl: iconOk ? icon : "" };
}
