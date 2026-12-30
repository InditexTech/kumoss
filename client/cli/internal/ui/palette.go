// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

// Package ui is the CLI's look: the palette, the styles built on it, and the
// renderers every command and the dashboard share. It owns the one decision
// about the terminal — colour, width, interactive or piped — so no command
// detects that for itself.
package ui

import (
	"image/color"

	"charm.land/lipgloss/v2"
)

// Palette is the brand's colours resolved for one background. The brand is
// monochrome with an indigo accent; teal is the secondary accent, and green,
// amber and red are reserved for state so they keep their meaning.
type Palette struct {
	Primary   color.Color // indigo: titles, focus, selection
	Secondary color.Color // teal: commands, paths, links, values worth copying
	Text      color.Color // body text
	Muted     color.Color // labels, descriptions, help
	Faint     color.Color // rules, placeholders, enumerators
	Border    color.Color // table and box borders
	Surface   color.Color // badges and the selected row's background
	OnAccent  color.Color // text on a Primary or Secondary background
	OK        color.Color
	Warn      color.Color
	Err       color.Color
}

// NewPalette resolves the palette for a dark or a light background. The
// light variants are a step darker so they keep their contrast on white.
func NewPalette(dark bool) Palette {
	c := lipgloss.LightDark(dark)
	hex := lipgloss.Color
	return Palette{
		Primary:   c(hex("#4F46E5"), hex("#8B87FF")),
		Secondary: c(hex("#0D9488"), hex("#2DD4BF")),
		Text:      c(hex("#1F2937"), hex("#E5E7EB")),
		Muted:     c(hex("#6B7280"), hex("#9CA3AF")),
		Faint:     c(hex("#9CA3AF"), hex("#4B5563")),
		Border:    c(hex("#D1D5DB"), hex("#3F3F46")),
		Surface:   c(hex("#EEF2FF"), hex("#26244A")),
		OnAccent:  hex("#FFFFFF"),
		OK:        c(hex("#15803D"), hex("#4ADE80")),
		Warn:      c(hex("#B45309"), hex("#FBBF24")),
		Err:       c(hex("#DC2626"), hex("#F87171")),
	}
}
