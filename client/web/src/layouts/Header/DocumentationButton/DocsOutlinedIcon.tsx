// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
// SPDX-FileCopyrightText: Google LLC
//
// SPDX-License-Identifier: Apache-2.0

import { SvgIcon, type SvgIconProps } from "@mui/material";

/**
 * Material Symbols "docs" (Outlined, FILL 0, wght 400, GRAD 0, opsz 24),
 * by Google under Apache-2.0. `@mui/icons-material` ships the older
 * Material Icons set, which has no such glyph, so the path is inlined —
 * the 24-unit export, so it sits on SvgIcon's default `0 0 24 24` grid
 * like every other header icon. No fill: it inherits `currentColor`.
 */
function DocsOutlinedIcon(props: SvgIconProps) {
  return (
    <SvgIcon {...props}>
      <path d="M7,22q-0.82,0-1.41-0.59T5,20V4Q5,3.17 5.59,2.59T7,2h6.18q0.4,0 0.76,0.15t0.64,0.43l3.85,3.85Q18.7,6.7 18.85,7.06T19,7.82V20q0,0.82-0.59,1.41T17,22H7ZM11,4H7V20H17V10H14q-1.25,0-2.13-0.88T11,7V4Zm2,0V7q0,0.43 0.29,0.71T14,8h3V7.82L13.18,4H13ZM10,19q-0.42,0-0.71-0.29Q9,18.43 9,18t0.29-0.71Q9.58,17 10,17h2q0.43,0 0.71,0.29T13,18t-0.29,0.71T12,19H10Zm0-4q-0.42,0-0.71-0.29T9,14t0.29-0.71Q9.58,13 10,13h4q0.43,0 0.71,0.29T15,14t-0.29,0.71T14,15H10Z" />
    </SvgIcon>
  );
}

export default DocsOutlinedIcon;
