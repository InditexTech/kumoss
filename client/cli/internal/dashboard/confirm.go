// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package dashboard

import (
	"charm.land/bubbles/v2/key"
	tea "charm.land/bubbletea/v2"
	"charm.land/huh/v2"

	"github.com/InditexTech/kumoss/client/cli/internal/ui"
)

// confirmedMsg is the dialog's answer.
type confirmedMsg struct {
	ok       bool
	action   Action
	services []string
}

// confirmModal is a huh confirm drawn over the dashboard, for the actions
// that stop or replace something. It defaults to no.
type confirmModal struct {
	form     *huh.Form
	ok       bool
	action   Action
	services []string
}

func newConfirm(a Action, question, detail string, services []string, dark bool) *confirmModal {
	c := &confirmModal{action: a, services: services}
	km := huh.NewDefaultKeyMap()
	km.Quit = key.NewBinding(key.WithKeys("esc", "ctrl+c", "q"))
	c.form = huh.NewForm(huh.NewGroup(
		huh.NewConfirm().
			Title(question).
			Description(detail).
			Affirmative("Yes").
			Negative("No").
			Value(&c.ok),
	)).WithTheme(ui.HuhThemeFor(dark)).WithKeyMap(km).WithShowHelp(false).WithWidth(56)
	// Embedded, the form must not quit the program: its outcome comes back
	// as a message instead.
	c.form.SubmitCmd = func() tea.Msg { return confirmedMsg{ok: c.ok, action: a, services: services} }
	c.form.CancelCmd = func() tea.Msg { return confirmedMsg{action: a, services: services} }
	return c
}

func (c *confirmModal) init() tea.Cmd { return c.form.Init() }

func (c *confirmModal) update(msg tea.Msg) tea.Cmd {
	f, cmd := c.form.Update(msg)
	if form, ok := f.(*huh.Form); ok {
		c.form = form
	}
	return cmd
}

func (c *confirmModal) view(th *ui.Theme) string {
	return th.Box.BorderForeground(th.P.Primary).Padding(1, 2).Render(c.form.View())
}
