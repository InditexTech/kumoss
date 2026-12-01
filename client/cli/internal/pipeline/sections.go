// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package pipeline

import (
	"github.com/InditexTech/kumoss/client/cli/internal/state"
	"github.com/InditexTech/kumoss/client/cli/internal/tui"
)

// Section is one editable group of answers, the unit of `kumoss config
// <section>`. Services are the containers to recreate, not restart: compose
// compares the service definition, not the bytes of a mounted .env, so a
// restart would keep the old values.
type Section struct {
	Name     string
	Services []string
	// Ask runs the section's forms on s. Returned errors abort the edit.
	Ask func(ui SectionUI, s *state.State) error
}

// SectionUI is the slice of tui.UI the sections need. Narrow on purpose, so a
// test can stub one section without the whole wizard.
type SectionUI interface {
	LLM(s *state.State) error
	Git(s *state.State) error
	Cloud(s *state.State) error
	Engine(s *state.State) error
	Storage(s *state.State) error
	Mapping(s *state.State) error
	Langfuse(s *state.State) error
	Notifications(s *state.State) error
	// RotateSecrets returns the keys to regenerate; empty keeps them all.
	RotateSecrets(found []Secret) ([]string, error)
}

// Secret is one rotatable value, mirroring tui.Secret.
type Secret = tui.Secret

// Sections is the registry, in the order `kumoss config` lists them. Built
// rather than declared: a section whose forms the wizard hides has nothing to
// reopen, so it is not offered either.
var Sections = visibleSections(allSections)

// visibleSections drops the sections whose forms are off. They stay in the
// list below, so turning a form back on turns its section back on with it.
func visibleSections(all []Section) []Section {
	hidden := map[string]bool{
		"mapping":  tui.MappingFormHidden,
		"langfuse": tui.LangfuseFormHidden,
	}
	out := make([]Section, 0, len(all))
	for _, s := range all {
		if !hidden[s.Name] {
			out = append(out, s)
		}
	}
	return out
}

var allSections = []Section{
	{Name: "llm", Services: []string{"core"}, Ask: func(ui SectionUI, s *state.State) error { return ui.LLM(s) }},
	{Name: "git", Services: []string{"core"}, Ask: func(ui SectionUI, s *state.State) error { return ui.Git(s) }},
	{Name: "cloud", Services: []string{"iac"}, Ask: func(ui SectionUI, s *state.State) error { return ui.Cloud(s) }},
	{Name: "engine", Services: []string{"iac"}, Ask: func(ui SectionUI, s *state.State) error { return ui.Engine(s) }},
	// object-storage too: the console answer changes that service's own
	// definition, not just what core and iac read.
	{Name: "storage", Services: []string{"core", "iac", "object-storage"}, Ask: func(ui SectionUI, s *state.State) error { return ui.Storage(s) }},
	{Name: "mapping", Services: []string{"core", "mapping"}, Ask: func(ui SectionUI, s *state.State) error { return ui.Mapping(s) }},
	// langfuse-web too: the key pair is part of its definition, and a
	// container whose definition changed only picks it up when recreated.
	{Name: "langfuse", Services: []string{"core", "langfuse-web"}, Ask: func(ui SectionUI, s *state.State) error { return ui.Langfuse(s) }},
	{Name: "notifications", Services: []string{"core", "notifications"}, Ask: func(ui SectionUI, s *state.State) error { return ui.Notifications(s) }},
	// mapping too: its bearer token is one of the three, and the sidecar only
	// takes the new value when its container comes back with it.
	{Name: "secrets", Services: []string{"core", "iac", "notifications", "mapping"}, Ask: rotateSecrets},
}

// SectionByName returns the section, or nil.
func SectionByName(name string) *Section {
	for i := range Sections {
		if Sections[i].Name == name {
			return &Sections[i]
		}
	}
	return nil
}

// rotateSecrets regenerates the bearer tokens on both sides of each pair. It
// is the only place that does: every other flow reuses what is installed.
//
// Clearing a token is what rotates it — the writer generates a fresh value for
// an empty one. An empty answer keeps all three, since rotating breaks any
// client still holding the old value.
func rotateSecrets(ui SectionUI, s *state.State) error {
	rotate, err := ui.RotateSecrets(existingSecretList(s.Secrets))
	if err != nil {
		return err
	}
	for _, key := range rotate {
		switch key {
		case "KUMOSS_IAC_TOKEN":
			s.Secrets.IACToken = ""
		case "KUMOSS_NOTIFICATIONS_TOKEN":
			s.Secrets.NotificationsToken = ""
		case "KUMOSS_MAPPING_TOKEN":
			s.Secrets.MappingToken = ""
		}
	}
	return nil
}

// rotatedTokens names the tokens this edit cleared, so the command can say
// what it is about to regenerate. A token is rotated exactly when it was
// installed and the section emptied it.
func rotatedTokens(before, after *state.State) []string {
	var out []string
	for _, t := range []struct {
		key      string
		was, now string
	}{
		{"KUMOSS_IAC_TOKEN", before.Secrets.IACToken, after.Secrets.IACToken},
		{"KUMOSS_NOTIFICATIONS_TOKEN", before.Secrets.NotificationsToken, after.Secrets.NotificationsToken},
		{"KUMOSS_MAPPING_TOKEN", before.Secrets.MappingToken, after.Secrets.MappingToken},
	} {
		if t.was != "" && t.now == "" {
			out = append(out, t.key)
		}
	}
	return out
}
