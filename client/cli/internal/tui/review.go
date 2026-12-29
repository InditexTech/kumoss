// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package tui

import (
	"fmt"
	"io"
	"os"
	"slices"
	"strconv"
	"strings"

	"charm.land/bubbles/v2/key"
	"charm.land/huh/v2"
	"charm.land/lipgloss/v2"

	"github.com/InditexTech/kumoss/client/cli/internal/state"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
)

// reviewChoice is the answer to the review screen: write the files, or
// reopen one section by its index in wizardSections.
type reviewChoice struct {
	write   bool
	section int
}

// reviewWrite is the select value for "write the files"; sections are 0..n.
const reviewWrite = -1

// reviewLoop shows the answers until the user writes them. Reopening a
// section runs its forms again, prefilled with what was just answered, and
// comes back here; leaving the screen with Esc or Ctrl-C aborts the run before
// anything is written.
func (w *Wizard) reviewLoop(s *state.State) error {
	choose := w.review
	if choose == nil {
		choose = w.reviewForm
	}
	for {
		c, err := choose(s)
		if err != nil {
			return err
		}
		if c.write {
			return nil
		}
		sections := w.wizardSections()
		if c.section < 0 || c.section >= len(sections) {
			return fmt.Errorf("review: no section %d", c.section)
		}
		w.sections = w.sections[:0]
		for _, sec := range sections {
			w.sections = append(w.sections, sec.name)
		}
		w.section = c.section
		if err := w.runSequence(s, sections[c.section].steps); err != nil {
			return err
		}
	}
}

// reviewKeyMap makes Esc leave the review, as its description promises; huh
// binds only Ctrl-C to quit.
func reviewKeyMap() *huh.KeyMap {
	km := huh.NewDefaultKeyMap()
	km.Quit = key.NewBinding(key.WithKeys("ctrl+c", "esc"))
	return km
}

// reviewForm is the real review screen: the summary table above a select.
func (w *Wizard) reviewForm(s *state.State) (reviewChoice, error) {
	sections := w.wizardSections()
	opts := []huh.Option[int]{huh.NewOption("Write the files", reviewWrite)}
	for i, sec := range sections {
		opts = append(opts, huh.NewOption("Change "+sec.name, i))
	}
	choice := reviewWrite
	form := huh.NewForm(huh.NewGroup(
		huh.NewSelect[int]().
			Title("Write these answers?").
			Description("Secrets are shown as set or not set. Esc or Ctrl-C leaves without writing.").
			Options(opts...).
			Value(&choice),
	)).WithKeyMap(reviewKeyMap())

	summary := w.renderSummary(s)
	var err error
	if w.Accessible {
		out := w.Out
		if out == nil {
			out = os.Stdout
		}
		_, _ = io.WriteString(out, summary+"\n")
		err = w.run(form)
	} else {
		// The summary is the header: it goes with the form.
		err = runWithHeader(form.WithTheme(ui.HuhThemeFor(w.dark())), summary)
	}
	if err != nil {
		return reviewChoice{}, err
	}
	if choice == reviewWrite {
		return reviewChoice{write: true}, nil
	}
	return reviewChoice{section: choice}, nil
}

// renderSummary lays the answers out as a table, one row per answer.
func (w *Wizard) renderSummary(s *state.State) string {
	th := w.theme()
	rows := summaryRows(s)
	data := make([][]string, len(rows))
	for i, r := range rows {
		section := r.section
		if i > 0 && rows[i-1].section == r.section {
			section = "" // one label per section reads as a group
		}
		data[i] = []string{section, r.key, r.value}
	}
	t := ui.NewWith(io.Discard, ui.Options{Rich: !w.Accessible, Width: ui.DefaultWidth})
	t.Theme = th
	title := th.Title.Render("◆ kumoss") + "  " + th.Heading.Render("Review your answers")
	return title + "\n\n" + t.Table([]string{"Section", "Setting", "Value"}, data, func(row, col int, cell string) lipgloss.Style {
		switch {
		case col == 0:
			return th.Accent.Bold(true)
		case col == 1:
			return th.Muted
		case cell == notSet || cell == "off":
			return th.Faint
		case cell == isSet:
			return th.OK
		}
		return th.Code
	})
}

// isSet and notSet stand in for a secret's value: the review never prints
// one, only whether it is there.
const (
	isSet  = "set"
	notSet = "not set"
)

type summaryRow struct{ section, key, value string }

// summaryRows is every answer worth confirming, in the wizard's order. A
// secret is only ever set or not set; an answer the hidden forms never ask
// is left out unless it holds something.
func summaryRows(s *state.State) []summaryRow {
	var rows []summaryRow
	add := func(section, key, value string) {
		if value == "" {
			value = notSet
		}
		rows = append(rows, summaryRow{section, key, value})
	}
	secret := func(v string) string {
		if v == "" {
			return notSet
		}
		return isSet
	}
	onOff := func(b bool) string {
		if b {
			return "on"
		}
		return "off"
	}

	add("LLM", "providers", strings.Join(s.LLM.Providers, ", "))
	add("LLM", "model", s.LLM.Model)
	add("LLM", "small model", s.LLM.SmallModel)
	if s.LLM.Temperature != nil {
		add("LLM", "temperature", strconv.FormatFloat(*s.LLM.Temperature, 'g', -1, 64))
	}
	for _, key := range sortedKeys(s.LLM.Credentials) {
		add("LLM", key, secret(s.LLM.Credentials[key]))
	}

	add("Git", "host", s.Git.Provider)
	if s.Git.User != "" {
		add("Git", "user", s.Git.User)
	}
	add("Git", "token", secret(s.Git.Token))

	add("Storage", "model", s.Storage.Model)
	if s.Storage.Model != bundledStorageModel {
		if s.Storage.EndpointURL != "" {
			add("Storage", "endpoint", s.Storage.EndpointURL)
		}
		if s.Storage.PublicEndpointURL != "" {
			add("Storage", "public endpoint", s.Storage.PublicEndpointURL)
		}
		add("Storage", "bucket", s.Storage.Bucket)
		if s.Storage.Region != "" {
			add("Storage", "region", s.Storage.Region)
		}
		for _, key := range sortedKeys(s.Storage.Credentials) {
			add("Storage", key, secret(s.Storage.Credentials[key]))
		}
	}
	if s.Storage.Model == bundledStorageModel {
		add("Storage", "console", onOff(s.Storage.ConsoleEnabled))
	}

	var picked []string
	for _, c := range clouds {
		if cloudPicked(s, c.Key) {
			picked = append(picked, c.Name)
		}
	}
	add("Cloud", "providers", strings.Join(picked, ", "))
	if a := s.Cloud.AWS; a != nil {
		add("Cloud", "AWS auth", a.Method)
		if a.Profile != "" {
			add("Cloud", "AWS profile", a.Profile)
		}
		if a.Method == "static" {
			add("Cloud", "AWS keys", secret(a.AccessKey+a.SecretKey))
		}
		if a.Region != "" {
			add("Cloud", "AWS region", a.Region)
		}
	}
	if a := s.Cloud.Azure; a != nil {
		add("Cloud", "Azure tenant", a.TenantID)
		add("Cloud", "Azure client", a.ClientID)
		add("Cloud", "Azure secret", secret(a.ClientSecret))
	}
	if g := s.Cloud.GCP; g != nil {
		if g.KeyFile != "" {
			add("Cloud", "GCP key file", g.KeyFile)
		} else {
			add("Cloud", "GCP key", secret(g.InlineJSON))
		}
	}
	if o := s.Cloud.OCI; o != nil {
		add("Cloud", "OCI config", o.ConfigPath)
	}
	if k := s.Cloud.Kubernetes; k != nil {
		add("Cloud", "kubeconfig", k.KubeconfigPath)
	}

	add("Engine", "binary", s.Engine.Binary)

	add("Notifications", "Slack", onOff(s.Notifications.Enabled))
	if s.Notifications.Enabled {
		add("Notifications", "webhook", secret(s.Notifications.SlackWebhookURL))
	}
	if !MappingFormHidden || s.Mapping.Enabled {
		add("Mapping", "repository mapping", onOff(s.Mapping.Enabled))
	}
	return rows
}

func sortedKeys(m map[string]string) []string {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	slices.Sort(keys)
	return keys
}
