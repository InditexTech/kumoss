// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Header documentation button target; unset = official docs, empty = hidden. */
  readonly VITE_DOCUMENTATION_URL?: string;
  /** Image replacing the built-in documentation icon; unset/empty keeps it. */
  readonly VITE_DOCUMENTATION_ICON_URL?: string;
}
