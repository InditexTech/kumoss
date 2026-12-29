// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package ui

import (
	"charm.land/lipgloss/v2"
)

// Symbols are the glyphs the styled output uses. Plain output never prints
// them: it keeps the words it always printed, so scripts that grep keep working.
const (
	SymOK      = "✓"
	SymFail    = "✗"
	SymWarn    = "!"
	SymBullet  = "•"
	SymArrow   = "›"
	SymPending = "○"
	SymSkip    = "–"
)

// Theme is the palette turned into the styles the renderers use.
type Theme struct {
	P Palette

	Title    lipgloss.Style // a screen or report title
	Heading  lipgloss.Style // a section inside a report
	Text     lipgloss.Style
	Muted    lipgloss.Style
	Faint    lipgloss.Style
	Accent   lipgloss.Style // the primary colour, not bold
	Code     lipgloss.Style // a command, a path, an env var
	Key      lipgloss.Style // the label in a key/value row
	Value    lipgloss.Style
	OK       lipgloss.Style
	Warn     lipgloss.Style
	Err      lipgloss.Style
	Box      lipgloss.Style // a rounded panel
	Callout  lipgloss.Style // a left-ruled note, for hints and fixes
	Badge    lipgloss.Style // a small filled label: the version, a tab
	ErrBadge lipgloss.Style
}

// NewTheme builds the styles for a dark or a light background.
func NewTheme(dark bool) *Theme {
	p := NewPalette(dark)
	s := lipgloss.NewStyle
	return &Theme{
		P:       p,
		Title:   s().Foreground(p.Primary).Bold(true),
		Heading: s().Foreground(p.Text).Bold(true),
		Text:    s().Foreground(p.Text),
		Muted:   s().Foreground(p.Muted),
		Faint:   s().Foreground(p.Faint),
		Accent:  s().Foreground(p.Primary),
		Code:    s().Foreground(p.Secondary),
		Key:     s().Foreground(p.Muted),
		Value:   s().Foreground(p.Text),
		OK:      s().Foreground(p.OK),
		Warn:    s().Foreground(p.Warn),
		Err:     s().Foreground(p.Err),
		Box: s().Border(lipgloss.RoundedBorder()).
			BorderForeground(p.Border).Padding(0, 1),
		Callout: s().Border(lipgloss.ThickBorder(), false, false, false, true).
			BorderForeground(p.Primary).PaddingLeft(1),
		Badge:    s().Foreground(p.OnAccent).Background(p.Primary).Padding(0, 1).Bold(true),
		ErrBadge: s().Foreground(p.OnAccent).Background(p.Err).Padding(0, 1).Bold(true),
	}
}

// State styles a health word: healthy and running read green, starting amber,
// anything that stopped or failed red.
func (t *Theme) State(word string) lipgloss.Style {
	switch word {
	case "ok", "healthy", "running", "started", "done":
		return t.OK
	case "starting", "restarting", "created", "pending", "paused":
		return t.Warn
	case "unhealthy", "exited", "dead", "removing", "unreachable", "failed":
		return t.Err
	}
	return t.Muted
}
