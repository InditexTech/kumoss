// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { ButtonBase } from "@mui/material";
import { documentationLink } from "@/constants/documentation";
import { STRINGS } from "@/constants/strings";
import headerStyles from "../Header.module.css";
import DocsOutlinedIcon from "./DocsOutlinedIcon";

/**
 * Header link to the documentation, opened in a new tab. Target and icon
 * are fixed at build time through `VITE_DOCUMENTATION_URL` and
 * `VITE_DOCUMENTATION_ICON_URL` (see constants/documentation.ts); a blank
 * URL hides the button. The built-in icon is the Material Symbols
 * outlined "docs" glyph.
 */
function DocumentationButton() {
  const link = documentationLink();
  if (!link) return null;

  return (
    <ButtonBase
      component="a"
      href={link.url}
      target="_blank"
      rel="noopener noreferrer"
      className={headerStyles.iconButton}
      aria-label={STRINGS.documentation.label}
      title={STRINGS.documentation.label}
    >
      {link.iconUrl ? (
        // Decorative: the link's aria-label already names it.
        <img src={link.iconUrl} alt="" className={headerStyles.headerIcon} />
      ) : (
        <DocsOutlinedIcon className={headerStyles.headerIcon} />
      )}
    </ButtonBase>
  );
}

export default DocumentationButton;
