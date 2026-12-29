// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package tui

import (
	"errors"
	"fmt"
	"io"
	"os"
	"strings"

	tea "charm.land/bubbletea/v2"
	"charm.land/huh/v2"

	"github.com/InditexTech/kumoss/client/cli/internal/ui"
)

// run shows a form that stands on its own: the prompts the pipeline asks
// outside the wizard's step sequence. They have no previous step to reach and
// two of them run after files are on disk, so no back key is bound here and
// ctrl+b keeps moving the cursor left inside their inputs.
func (w *Wizard) run(f *huh.Form) error {
	if w.Accessible {
		f = f.WithAccessible(true).WithInput(w.In).WithOutput(w.Out)
	}
	return f.WithTheme(ui.HuhThemeFor(w.dark())).Run()
}

// runStep shows one form of a step sequence, returning errBack when the user
// asked for the previous step.
//
// The back keys are bound on huh's Quit, so huh does its own teardown and
// reports ErrUserAborted; a bubbletea filter, which sees every key before huh
// does, records whether this exit was a back request and converts a shift+tab
// pressed at the top of the form into a key Quit binds.
func (w *Wizard) runStep(f *stepForm) error {
	if w.Accessible {
		// Accessible mode walks every field over plain line I/O and handles no
		// keys at all, so there is nothing to hook and no way back.
		return f.form.WithAccessible(true).WithInput(w.In).WithOutput(w.Out).Run()
	}
	f.resetBack()
	form := f.form
	filter := tea.WithFilter(func(_ tea.Model, msg tea.Msg) tea.Msg {
		press, ok := msg.(tea.KeyPressMsg)
		if !ok {
			return msg
		}
		out, back := f.filterKey(press, f.atFirstField(), f.selectFilterOpen())
		if back {
			f.back = true
		}
		return out
	})
	form = form.WithTheme(ui.HuhThemeFor(w.dark()))
	if header := w.header(); header != "" {
		return f.outcome(runWithHeader(form, header, filter))
	}
	return f.outcome(form.WithProgramOptions(filter).Run())
}

// runWithHeader runs form under header, the way huh's own Run does, inside a
// model that draws the header above the form. huh's WithViewHook cannot do
// it: it sets the content after the hook runs, so the hook's is lost.
func runWithHeader(form *huh.Form, header string, opts ...tea.ProgramOption) error {
	form.SubmitCmd = tea.Quit
	form.CancelCmd = tea.Interrupt
	m := &headerModel{form: form, header: header}
	_, err := tea.NewProgram(m, opts...).Run()
	if m.form.State == huh.StateAborted || errors.Is(err, tea.ErrInterrupted) {
		return huh.ErrUserAborted
	}
	if err != nil {
		return fmt.Errorf("huh: %w", err)
	}
	return nil
}

// headerModel is a huh form with a header drawn above it. The header goes
// when the form does, and the next form redraws it with the next section lit.
type headerModel struct {
	form   *huh.Form
	header string
}

func (m *headerModel) Init() tea.Cmd { return m.form.Init() }

func (m *headerModel) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	f, cmd := m.form.Update(msg)
	if form, ok := f.(*huh.Form); ok {
		m.form = form
	}
	return m, cmd
}

func (m *headerModel) View() tea.View {
	if m.form.State != huh.StateNormal {
		return tea.NewView("")
	}
	return tea.NewView(m.header + "\n\n" + m.form.View())
}

// header is the section progress line above every step form: each section,
// the current one lit, the ones before it ticked, and where in the sequence
// the form is. Empty outside a sequence of named sections.
func (w *Wizard) header() string {
	if len(w.sections) == 0 || w.section < 0 || w.section >= len(w.sections) {
		return ""
	}
	th := w.theme()
	var crumbs []string
	for i, name := range w.sections {
		switch {
		case i < w.section:
			crumbs = append(crumbs, th.OK.Render(ui.SymOK)+" "+th.Muted.Render(name))
		case i == w.section:
			crumbs = append(crumbs, th.Badge.Render(name))
		default:
			crumbs = append(crumbs, th.Faint.Render(name))
		}
	}
	sep := th.Faint.Render(" " + ui.SymArrow + " ")
	line := th.Title.Render("◆ kumoss") + "  " + strings.Join(crumbs, sep)
	if len(w.sections) > 1 {
		line += "  " + th.Muted.Render(fmt.Sprintf("%d/%d", w.section+1, len(w.sections)))
	}
	return line
}

// dark is the background the wizard draws for, detected once with its theme.
func (w *Wizard) dark() bool {
	w.theme()
	return w.isDark
}

// theme is the palette for the wizard's own chrome, detected once. huh asks
// the terminal for its background itself; KUMOSS_THEME overrides both.
func (w *Wizard) theme() *ui.Theme {
	if w.th == nil {
		var out io.Writer = os.Stdout
		if w.Out != nil {
			out = w.Out
		}
		t := ui.New(out, w.In)
		w.th, w.isDark = t.Theme, t.Dark
	}
	return w.th
}
