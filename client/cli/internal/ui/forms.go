// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package ui

import (
	"image/color"

	"charm.land/fang/v2"
	"charm.land/huh/v2"
	"charm.land/lipgloss/v2"
)

// HuhTheme is the wizard's and every prompt's look: huh's base layout with the
// brand palette, indigo for focus and teal for what is selected. It follows
// huh's own guess at the background; HuhThemeFor pins it instead.
var HuhTheme huh.Theme = huh.ThemeFunc(huhStyles)

// HuhThemeFor is HuhTheme for a known background. huh's own query gets no
// answer from some terminals and then assumes a light one, which draws the
// light palette on a dark screen; the CLI's detection assumes dark.
func HuhThemeFor(dark bool) huh.Theme {
	return huh.ThemeFunc(func(bool) *huh.Styles { return huhStyles(dark) })
}

// HuhStyles is the theme's styles for one background, for a form embedded in
// a program that already knows it.
func HuhStyles(dark bool) *huh.Styles { return huhStyles(dark) }

func huhStyles(dark bool) *huh.Styles {
	// KUMOSS_THEME wins over huh's own query, so a terminal that does not
	// answer it gets the same palette as the rest of the output.
	if d, ok := ThemeOverride(); ok {
		dark = d
	}
	t := huh.ThemeBase(dark)
	p := NewPalette(dark)
	s := lipgloss.NewStyle

	t.Focused.Base = t.Focused.Base.BorderForeground(p.Primary)
	t.Focused.Card = t.Focused.Base
	t.Focused.Title = s().Foreground(p.Primary).Bold(true)
	t.Focused.NoteTitle = s().Foreground(p.Primary).Bold(true).MarginBottom(1)
	t.Focused.Description = s().Foreground(p.Muted)
	t.Focused.Directory = s().Foreground(p.Secondary)
	t.Focused.File = s().Foreground(p.Text)
	t.Focused.ErrorIndicator = s().Foreground(p.Err).SetString(" *")
	t.Focused.ErrorMessage = s().Foreground(p.Err).SetString(" *")
	t.Focused.SelectSelector = s().Foreground(p.Primary).SetString(SymArrow + " ")
	t.Focused.NextIndicator = s().Foreground(p.Primary).MarginLeft(1).SetString("→")
	t.Focused.PrevIndicator = s().Foreground(p.Primary).MarginRight(1).SetString("←")
	t.Focused.Option = s().Foreground(p.Text)
	t.Focused.MultiSelectSelector = s().Foreground(p.Primary).SetString(SymArrow + " ")
	t.Focused.SelectedOption = s().Foreground(p.Secondary)
	t.Focused.SelectedPrefix = s().Foreground(p.Secondary).SetString("[" + SymOK + "] ")
	t.Focused.UnselectedOption = s().Foreground(p.Text)
	t.Focused.UnselectedPrefix = s().Foreground(p.Faint).SetString("[ ] ")
	t.Focused.FocusedButton = s().Foreground(p.OnAccent).Background(p.Primary).Padding(0, 2).MarginRight(1).Bold(true)
	t.Focused.BlurredButton = s().Foreground(p.Muted).Background(p.Surface).Padding(0, 2).MarginRight(1)
	t.Focused.Next = t.Focused.FocusedButton
	t.Focused.TextInput.Cursor = s().Foreground(p.Secondary)
	t.Focused.TextInput.Placeholder = s().Foreground(p.Faint)
	t.Focused.TextInput.Prompt = s().Foreground(p.Primary)
	t.Focused.TextInput.Text = s().Foreground(p.Text)

	t.Blurred = t.Focused
	t.Blurred.Base = t.Focused.Base.BorderStyle(lipgloss.HiddenBorder())
	t.Blurred.Card = t.Blurred.Base
	t.Blurred.Title = s().Foreground(p.Muted).Bold(true)
	t.Blurred.NextIndicator = s()
	t.Blurred.PrevIndicator = s()
	t.Blurred.TextInput.Prompt = s().Foreground(p.Faint)

	t.Group.Title = t.Focused.Title
	t.Group.Description = t.Focused.Description
	t.Help.ShortKey = s().Foreground(p.Muted)
	t.Help.ShortDesc = s().Foreground(p.Faint)
	t.Help.ShortSeparator = s().Foreground(p.Faint)
	t.Help.FullKey = t.Help.ShortKey
	t.Help.FullDesc = t.Help.ShortDesc
	t.Help.FullSeparator = t.Help.ShortSeparator
	return t
}

// FangColorScheme styles the help and error output fang draws for cobra.
// KUMOSS_THEME overrides the background fang detected, as it does everywhere.
func FangColorScheme(c lipgloss.LightDarkFunc) fang.ColorScheme {
	if dark, ok := ThemeOverride(); ok {
		c = lipgloss.LightDark(dark)
	}
	light, dark := NewPalette(false), NewPalette(true)
	return fang.ColorScheme{
		Base:           c(light.Text, dark.Text),
		Title:          c(light.Primary, dark.Primary),
		Description:    c(light.Text, dark.Text),
		Codeblock:      c(lipgloss.Color("#F5F5FF"), lipgloss.Color("#1B1A2E")),
		Program:        c(light.Primary, dark.Primary),
		DimmedArgument: c(light.Muted, dark.Muted),
		Comment:        c(light.Muted, dark.Muted),
		Flag:           c(light.Secondary, dark.Secondary),
		FlagDefault:    c(light.Faint, dark.Faint),
		Command:        c(light.Secondary, dark.Secondary),
		QuotedString:   c(light.Warn, dark.Warn),
		Argument:       c(light.Text, dark.Text),
		Help:           c(light.Muted, dark.Muted),
		Dash:           c(light.Faint, dark.Faint),
		ErrorHeader:    [2]color.Color{light.OnAccent, c(light.Err, dark.Err)},
		ErrorDetails:   c(light.Err, dark.Err),
	}
}
