// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package tui

import (
	"errors"

	"github.com/InditexTech/kumoss/client/cli/internal/state"
)

// LLM asks the providers, the models, the knobs and every provider's
// credentials.
func (w *Wizard) LLM(s *state.State) error { return w.runSection(s, "LLM", w.llmSteps()) }

// Git asks the push provider, the author identity and the credentials.
func (w *Wizard) Git(s *state.State) error { return w.runSection(s, "Git", w.gitSteps()) }

// Cloud asks the credential group of each picked cloud.
func (w *Wizard) Cloud(s *state.State) error { return w.runSection(s, "Cloud", w.cloudSteps()) }

// Engine asks OpenTofu or Terraform.
func (w *Wizard) Engine(s *state.State) error { return w.runSection(s, "Engine", w.engineSteps()) }

// Storage asks for the store the artifacts and the state live in.
func (w *Wizard) Storage(s *state.State) error { return w.runSection(s, "Storage", w.stateSteps()) }

// Notifications asks for the Slack webhook and whether to use it.
func (w *Wizard) Notifications(s *state.State) error {
	return w.runSection(s, "Notifications", w.notifySteps())
}

// Mapping turns the repository-mapping sidecar on and takes its prefix.
func (w *Wizard) Mapping(s *state.State) error { return w.runSection(s, "Mapping", w.mappingSteps()) }

// Langfuse takes the project key pair the core and langfuse-web must share.
func (w *Wizard) Langfuse(s *state.State) error {
	return w.runSection(s, "Langfuse", w.langfuseSteps())
}

// runSection asks one section on its own, as `kumoss config <section>`
// does: the progress header names just that section.
func (w *Wizard) runSection(s *state.State, name string, steps []step) error {
	w.sections, w.section = []string{name}, 0
	defer func() { w.sections = nil }()
	return w.runSequence(s, steps)
}

func (w *Wizard) gitSteps() []step {
	return []step{func(s *state.State) error { return w.formStep(w.gitStep, s) }}
}

func (w *Wizard) cloudSteps() []step {
	return []step{func(s *state.State) error { return w.formStep(w.cloudStep, s) }}
}

func (w *Wizard) engineSteps() []step {
	return []step{func(s *state.State) error { return w.formStep(w.engineStep, s) }}
}

func (w *Wizard) notifySteps() []step {
	return []step{func(s *state.State) error { return w.formStep(w.notificationsStep, s) }}
}

// MappingFormHidden keeps the repository-mapping question off the wizard. The
// sidecar is off unless config.yaml already enables it, which the renderer
// seeds from; the form, its prefix field and the `mapping` section come back
// by flipping this.
const MappingFormHidden = true

// LangfuseFormHidden keeps the Langfuse key pair off the wizard. Blank is the
// supported answer — the bundled stack provisions a development pair on its
// first start, and a project's keys can only be changed from its UI after
// that — so the form asked for something a default install never needs.
const LangfuseFormHidden = true

// StorageConsoleFormHidden keeps the console question and its credentials off
// the wizard. The console is on, with the container's own keys.
const StorageConsoleFormHidden = true

// LLMLimitsFormHidden keeps the completion cap and the per-call timeout off
// the LLM settings form. Both are pointers, and nil means the repo's value
// stands, so not asking is what hands config.yaml its own max_output_tokens
// and timeout — on a fresh install the shipped ones, on a reconfigure
// whatever the installed file holds.
const LLMLimitsFormHidden = true

// GitAuthorFormHidden keeps the commit author name and email off the wizard.
// Both are what the shipped config.yaml already says, and the renderer writes
// neither when the state has none, so the file's values stand. An install
// that recorded its own keeps them: they are written whenever they are there.
const GitAuthorFormHidden = true

func (w *Wizard) mappingSteps() []step {
	if MappingFormHidden {
		return nil
	}
	return []step{func(s *state.State) error { return w.formStep(w.mappingStep, s) }}
}

func (w *Wizard) langfuseSteps() []step {
	if LangfuseFormHidden {
		return nil
	}
	return []step{func(s *state.State) error { return w.formStep(w.langfuseStep, s) }}
}

// stateSteps splits the model from its settings: the fields below depend on
// which model was picked, and huh cannot add fields to a running form. The
// bundled store asks nothing but the console, the only one it has to turn on.
func (w *Wizard) stateSteps() []step {
	return []step{
		w.storageModelStep,
		func(s *state.State) error {
			if s.Storage.Model == bundledStorageModel {
				return errSkip
			}
			return w.formStep(w.storageStep, s)
		},
		w.storageConsoleStep,
		func(s *state.State) error {
			if StorageConsoleFormHidden || !bundledConsole(s) {
				return errSkip
			}
			return w.formStep(w.storageConsoleKeysStep, s)
		},
	}
}

// bundledConsole reports whether the console keys are worth asking for: only
// the bundled store has a console, and only when it is switched on.
func bundledConsole(s *state.State) bool {
	return s.Storage.Model == bundledStorageModel && s.Storage.ConsoleEnabled
}

// formStep runs one form and its commit, the shape every section shares.
//
// The commit also runs when the user leaves backwards: several forms bind
// their fields to locals and copy them into the state only once the form
// returns, so skipping it would throw away whatever was typed into the form
// being left. Every local is seeded from the state when the form is built, so
// committing a field the user never reached writes back what it already held.
func (w *Wizard) formStep(build func(*state.State) (*stepForm, func()), s *state.State) error {
	form, commit := build(s)
	err := w.execStep(form)
	if err == nil || errors.Is(err, errBack) {
		commit()
	}
	return err
}
