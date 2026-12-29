// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package tui

import (
	"errors"
	"strconv"
	"strings"

	"charm.land/bubbles/v2/key"
	"charm.land/huh/v2"

	"github.com/InditexTech/kumoss/client/cli/internal/state"
)

// SelectStateAction asks what to do with an existing kumoss.yaml.
func (w *Wizard) SelectStateAction() (Mode, error) {
	mode := ModeFresh
	form := huh.NewForm(
		huh.NewGroup(
			huh.NewSelect[Mode]().
				Title("There is an existing kumoss.yaml state file. Choose an action").
				Options(
					huh.NewOption("Reconfigure", ModeReconfigure),
					huh.NewOption("Keep it as is and continue", ModeKeep),
				).
				Value(&mode),
		),
	)
	if err := w.run(form); err != nil {
		return ModeFresh, err
	}
	return mode, nil
}

// Configure runs the forms and fills s: pre-filled in ModeReconfigure, empty
// in ModeFresh, never called for ModeKeep. Credentials land in the yaml:"-"
// maps, so they reach the .env files and never kumoss.yaml.
func (w *Wizard) Configure(mode Mode, s *state.State) error {
	if mode == ModeKeep {
		return nil
	}

	if err := w.runSequence(s, w.allSteps()); err != nil {
		return err
	}
	if !w.Review {
		return nil
	}
	return w.reviewLoop(s)
}

// wizardSection is one named part of the wizard: its title in the progress
// header and on the review screen, and its forms.
type wizardSection struct {
	name  string
	steps []step
}

// wizardSections is every section in the order the wizard asks them. A
// section whose form is hidden has no steps and is left out, so the header
// never lights a section that asks nothing.
func (w *Wizard) wizardSections() []wizardSection {
	var out []wizardSection
	for _, sec := range []wizardSection{
		{"LLM", w.llmSteps()},
		{"Git", w.gitSteps()},
		{"Storage", w.stateSteps()},
		{"Cloud", w.cloudSteps()},
		{"Engine", w.engineSteps()},
		{"Notifications", w.notifySteps()},
		{"Mapping", w.mappingSteps()},
		{"Langfuse", w.langfuseSteps()},
	} {
		if len(sec.steps) > 0 {
			out = append(out, sec)
		}
	}
	return out
}

// allSteps is every section's forms as one flat list, in the order the wizard
// asks them. Flat, not a sequence per section: the back keys walk this list, so
// leaving the first form of a section has to land on the last form of the one
// before it, not on the first form of its own section. Each step records its
// section as it starts, which is all the progress header needs.
func (w *Wizard) allSteps() []step {
	sections := w.wizardSections()
	w.sections = w.sections[:0]
	var all []step
	for i, sec := range sections {
		w.sections = append(w.sections, sec.name)
		for _, st := range sec.steps {
			all = append(all, func(s *state.State) error {
				w.section = i
				return st(s)
			})
		}
	}
	return all
}

// multiSelectKeyMap renames the toggle help to "space". huh labels it "x",
// hiding the obvious key on a list of checkboxes. Both stay bound.
func multiSelectKeyMap() *huh.KeyMap {
	km := huh.NewDefaultKeyMap()
	km.MultiSelect.Toggle = key.NewBinding(
		key.WithKeys("space", "x"),
		key.WithHelp("space", "toggle"),
	)
	return km
}

// RotateSecrets returns the keys to regenerate. Selecting nothing keeps every
// secret, the safe default: rotating breaks any client holding the old one.
func (w *Wizard) RotateSecrets(found []Secret) ([]string, error) {
	opts := make([]huh.Option[string], len(found))
	for i, s := range found {
		opts[i] = huh.NewOption(s.Label+" ("+s.Key+")", s.Key)
	}
	var rotate []string
	form := huh.NewForm(
		huh.NewGroup(
			huh.NewMultiSelect[string]().
				Title("Secrets already present in the env files").
				Description("Space (or x) toggles a secret, enter confirms. Select any to regenerate; leave all unselected to keep the running stack working.").
				Options(opts...).
				// One line per secret, plus title, description and help bar.
				Height(len(opts) + 5).
				Value(&rotate),
		),
	).WithKeyMap(multiSelectKeyMap())
	if err := w.run(form); err != nil {
		return nil, err
	}
	return rotate, nil
}

// ConfirmRegenerate defaults to no: losing a hand-edited file is silent.
func (w *Wizard) ConfirmRegenerate(what string) (bool, error) {
	regenerate := false
	form := huh.NewForm(
		huh.NewGroup(
			huh.NewConfirm().
				Title(what + " already exists. Regenerate it?").
				Description("Regenerating discards any manual edits to the file.").
				Affirmative("Regenerate").
				Negative("Keep it").
				Value(&regenerate),
		),
	)
	if err := w.run(form); err != nil {
		return false, err
	}
	return regenerate, nil
}

// RunDocker asks whether to start now; the pipeline picks detached or not.
func (w *Wizard) RunDocker() (bool, error) {
	run := true
	form := huh.NewForm(
		huh.NewGroup(
			huh.NewConfirm().
				Title("Start the Kumoss stack now?").
				Description("Yes pulls the missing images and starts the stack: `docker compose up -d`, or in the foreground with --foreground.").
				Affirmative("Start it").
				Negative("Not now").
				Value(&run),
		),
	)
	if err := w.run(form); err != nil {
		return false, err
	}
	return run, nil
}

// providerLimit is the most providers a setup can name: the complex and the
// cheap model, one vendor each.
const providerLimit = 2

// llmPreselect maps stored prefixes back to select rows. "Other" has an empty
// prefix and is the -1 row, so it must be carried through rather than dropped:
// walking back to this form and forward again would otherwise lose the pick.
func llmPreselect(prefixes []string) []int {
	var picked []int
	for _, prefix := range prefixes {
		picked = append(picked, providerIndex(prefix))
	}
	return picked
}

// llmProviderStep writes the chosen rows into s.LLM.Providers as prefixes, in
// option-list order — huh returns multi-select values in list order, not press
// order, so llmRoleStep decides which of two leads. One provider covers both
// model roles; two let the complex and the cheap model come from different
// vendors. Preselected from the stored prefixes on reconfigure.
func (w *Wizard) llmProviderStep(s *state.State) error {
	picked := llmPreselect(s.LLM.Providers)

	form := newStepForm(
		newStepGroup(
			huh.NewMultiSelect[int]().
				Title("LLM providers").
				Description("Pick one, or two to use a different vendor for the complex and the light model. Space (or x) toggles, enter confirms.").
				Options(llmProviderOptions()...).
				// One line per provider, plus title, description and help bar.
				Height(len(llmProviders) + 6).
				Limit(providerLimit).
				Value(&picked),
		).Title("LLM provider"),
	)
	err := w.execStep(form)
	// Kept on a back too, so stepping away to fix an earlier answer does not
	// revert the pick. The rows are kept beside the prefixes: two rows share
	// the "openai" prefix, so only the row says which one was picked.
	if err == nil || errors.Is(err, errBack) {
		w.llmPicked = picked
		s.LLM.Providers = prefixesOf(picked)
	}
	if err != nil {
		return err
	}
	if len(picked) == 0 {
		return errors.New("pick at least one LLM provider")
	}
	return nil
}

// prefixesOf turns picked select rows into the prefixes state stores.
func prefixesOf(picked []int) []string {
	prefixes := make([]string, 0, len(picked))
	for _, idx := range picked {
		prefixes = append(prefixes, providerAt(idx).Prefix)
	}
	return prefixes
}

// llmRoleStep reorders s.LLM.Providers so index 0 is the provider serving the
// complex-tasks model; the other serves the cheap one. Preselected from the
// stored model so a reconfigure keeps the same split. Skipped unless exactly
// two providers were picked: with one, any order is role order.
func (w *Wizard) llmRoleStep(s *state.State) error {
	if len(s.LLM.Providers) != providerLimit {
		return errSkip
	}
	providers := w.llmProvidersOf(s)
	idx := 0
	// A stored model matching neither pick leaves the list order alone, which
	// is the same default a fresh run gets.
	// An empty prefix must not count: with no stored model prefixOf is "",
	// which would match the Other row's empty prefix and preselect it.
	if complexPrefix := prefixOf(s.LLM.Model); complexPrefix != "" && complexPrefix == providers[1].Prefix {
		idx = 1
	}
	form := newStepForm(
		newStepGroup(
			huh.NewSelect[int]().
				Title("Provider for the Primary Model").
				Description("Serves llm.model; the other serves llm.small_model.").
				Options(
					huh.NewOption(providers[0].Name, 0),
					huh.NewOption(providers[1].Name, 1),
				).
				Value(&idx),
		).Title("LLM model roles"),
	)
	err := w.execStep(form)
	if err == nil || errors.Is(err, errBack) {
		if idx == 1 {
			s.LLM.Providers[0], s.LLM.Providers[1] = s.LLM.Providers[1], s.LLM.Providers[0]
			if len(w.llmPicked) == providerLimit {
				w.llmPicked[0], w.llmPicked[1] = w.llmPicked[1], w.llmPicked[0]
			}
		}
	}
	return err
}

// llmProviderAt resolves slot i to its provider row. The row the user picked
// is authoritative; the stored prefix is the fallback for a reconfigure that
// has not reopened the provider form yet, where it is all there is.
func (w *Wizard) llmProviderAt(s *state.State, i int) llmProvider {
	if i < len(w.llmPicked) {
		return providerAt(w.llmPicked[i])
	}
	return providerAt(providerIndex(s.LLM.Providers[i]))
}

// llmProvidersOf resolves every picked slot to its provider row.
func (w *Wizard) llmProvidersOf(s *state.State) []llmProvider {
	providers := make([]llmProvider, 0, len(s.LLM.Providers))
	for i := range s.LLM.Providers {
		providers = append(providers, w.llmProviderAt(s, i))
	}
	return providers
}

// llmProviderSlot asks slot i's models and credentials. Slot 0 serves the
// complex role and slot 1 the cheap one; a single provider fills both. The
// slot count is fixed so the step list never changes length, and a slot
// nobody picked skips itself.
func (w *Wizard) llmProviderSlot(i int) step {
	return func(s *state.State) error {
		if i >= len(s.LLM.Providers) {
			return errSkip
		}
		if s.LLM.Credentials == nil {
			s.LLM.Credentials = map[string]string{}
		}
		provider := w.llmProviderAt(s, i)
		return w.llmProviderForm(s, provider, i == 0, len(s.LLM.Providers))
	}
}

// llmFreeformSlot asks slot i's hand-entered credential pairs. It sits next to
// its own provider rather than at the end, so the order matches the single
// inline prompt it replaces.
func (w *Wizard) llmFreeformSlot(i int) step {
	return func(s *state.State) error {
		if i >= len(s.LLM.Providers) {
			return errSkip
		}
		if !w.llmProviderAt(s, i).Freeform {
			return errSkip
		}
		if s.LLM.Credentials == nil {
			s.LLM.Credentials = map[string]string{}
		}
		return w.collectFreeformCredentials(s)
	}
}

// llmSteps is the LLM section: seven slots, fixed in number, each skipping
// itself when the answers so far do not call for it. A fixed list is what lets
// the wizard walk backwards into the section and land on the last form that
// actually applies.
func (w *Wizard) llmSteps() []step {
	return []step{
		w.llmProviderStep,
		w.llmRoleStep,
		w.llmKnobsStep,
		w.llmProviderSlot(0),
		w.llmFreeformSlot(0),
		w.llmProviderSlot(1),
		w.llmFreeformSlot(1),
	}
}

// llmKnobsStep asks the settings both models share.
//
// Only the temperature, while LLMLimitsFormHidden stands: the cap and the
// timeout are left as pointers nobody set, which is what keeps config.yaml's
// own values. A knob the state does not hold is not written, so the shipped
// max_output_tokens and timeout stand on a fresh install and a hand-tuned
// pair survives a reconfigure.
func (w *Wizard) llmKnobsStep(s *state.State) error {
	seed := llmDefaults(w.Doc)
	// huh binds *string, so each knob gets a local that commit parses back once
	// the form has run. A value neither the state nor the file set stays blank:
	// pre-filling 0 would claim an answer nobody gave.
	temp := firstNonEmpty(knobFloat(s.LLM.Temperature), seed.temperature)
	maxTokens := firstNonEmpty(knobInt(s.LLM.MaxOutputTokens), seed.maxTokens)
	timeout := firstNonEmpty(knobFloat(s.LLM.Timeout), seed.timeout)
	fields := []huh.Field{
		huh.NewInput().
			Title(titled("Temperature", false)).
			Description("0–1, sent with every chat completion (default 0.1).").
			Value(&temp).
			Validate(floatRange(0, 1)),
	}
	if !LLMLimitsFormHidden {
		fields = append(fields,
			huh.NewInput().
				Title(titled("Max output tokens", false)).
				Description("Completion cap per call (default 64000).").
				Value(&maxTokens).
				Validate(intMin(1)),
			huh.NewInput().
				Title(titled("Timeout (seconds)", false)).
				Description("Per inference call, before retries (default 600).").
				Value(&timeout).
				Validate(floatMin(0)))
	}
	err := w.execStep(newStepForm(newStepGroup(fields...).Title("LLM settings")))
	if err == nil || errors.Is(err, errBack) {
		s.LLM.Temperature = parseKnobFloat(temp)
		if !LLMLimitsFormHidden {
			s.LLM.MaxOutputTokens = parseKnobInt(maxTokens)
			s.LLM.Timeout = parseKnobFloat(timeout)
		}
	}
	return err
}

// llmProviderForm asks one provider's models and credentials. complex is true
// for the provider serving the complex role; count is how many were picked, so a
// lone provider is asked for both of its models.
func (w *Wizard) llmProviderForm(s *state.State, provider llmProvider, complex bool, count int) error {
	seed := llmDefaults(w.Doc)
	// Two providers: the first serves the complex role, the second the cheap
	// one. One provider fills both, so its second model comes from the same row.
	var model, small string
	if complex {
		model = modelFor(s.LLM.Model, seed.model, provider.DefaultModel, provider.Prefix)
	}
	if !complex || count == 1 {
		small = modelFor(s.LLM.SmallModel, seed.small, provider.DefaultSmallModel, provider.Prefix)
	}

	values := make([]string, len(provider.Credentials))
	fields := []huh.Field{}
	if complex {
		fields = append(fields, huh.NewInput().
			Title(titled("Primary model (complex tasks)", false)).
			Description(modelHint(provider)+" — code generation, planning.").
			Value(&model).
			Validate(required))
	}
	// A provider picked alone fills both roles, so it is asked for both models.
	if !complex || count == 1 {
		title, hint := "Lightweight model", " — filtering, summaries, status."
		if complex {
			title = "Primary model and Lightweight model"
			hint = " — the same provider serves both."
		}
		fields = append(fields, huh.NewInput().
			Title(titled(title, false)).
			Description(modelHint(provider)+hint).
			Value(&small).
			Validate(required))
	}
	for i, c := range provider.Credentials {
		values[i] = s.LLM.Credentials[c.Name]
		optional := optionalCredentials[c.Name]
		field := huh.NewInput().
			Title(titled(c.Title, optional)).
			Description(c.Name).
			Value(&values[i])
		if c.Secret {
			field.EchoMode(huh.EchoModePassword)
		}
		// A blank key is a stack that cannot call the model: block it here
		// rather than at `kumoss run`. Only the optional ones may stay empty.
		if !optional {
			field.Validate(required)
		}
		fields = append(fields, field)
	}
	form := newStepForm(newStepGroup(fields...).Title("LLM — " + provider.Name))
	err := w.execStep(form)
	// Also on a back: these are locals seeded from the state, so an API key
	// typed here survives stepping away to fix an earlier answer. A freeform
	// provider's hand-entered pairs are their own slot, right after this one.
	if err == nil || errors.Is(err, errBack) {
		if complex {
			s.LLM.Model = model
		}
		if !complex || count == 1 {
			s.LLM.SmallModel = small
		}
		for i, c := range provider.Credentials {
			s.LLM.Credentials[c.Name] = values[i]
		}
	}
	return err
}

// modelFor picks what to show in a model box: the stored answer, else what
// config.yaml holds, else this provider's default — but only a candidate this
// provider actually serves. Dropping a provider leaves its model behind in the
// state, and offering that as the survivor's answer writes a stack that cannot
// call it: nothing would ask for the absent provider's key, and preflight
// would pass. A freeform provider has no prefix to check against, so anything
// stored for it stands.
func modelFor(stored, seeded, fallback, prefix string) string {
	for _, candidate := range []string{stored, seeded} {
		if candidate != "" && (prefix == "" || prefixOf(candidate) == prefix) {
			return candidate
		}
	}
	return fallback
}

// collectFreeformCredentials loops one form per pair until the name is left
// blank. The last value for a repeated name wins.
//
// The loop has no fixed length, so it cannot be a list of steps. Back out of
// the value form and the name form reopens; back out of the name form and the
// loop either hands the request up — when nothing has been entered, so the
// sequence reopens this provider's credential form — or finishes forward,
// keeping the pairs already given.
func (w *Wizard) collectFreeformCredentials(s *state.State) error {
	pairs := 0
	for {
		name := ""
		nameForm := newStepForm(
			newStepGroup(
				huh.NewInput().
					Title("Credential env-var name").
					Description("e.g. MY_PROVIDER_API_KEY. Leave blank to finish.").
					Value(&name),
			).Title("Credentials"),
		)
		if err := w.execStep(nameForm); err != nil {
			if errors.Is(err, errBack) {
				if pairs == 0 {
					return errBack
				}
				return nil
			}
			return err
		}
		if strings.TrimSpace(name) == "" {
			return nil
		}

		value := ""
		valueForm := newStepForm(
			newStepGroup(
				huh.NewInput().
					Title(titled("Value for "+name, false)).
					EchoMode(huh.EchoModePassword).
					Value(&value).
					Validate(required),
			).Title("Credentials"),
		)
		if err := w.execStep(valueForm); err != nil {
			if errors.Is(err, errBack) {
				// Reopen the name form; this pair is not committed.
				continue
			}
			return err
		}
		s.LLM.Credentials[name] = value
		pairs++
	}
}

// optionalTitle marks a field a blank answer is a supported setup for;
// requiredTitle is for the rest, so the form never leaves it to guesswork.
const (
	requiredTitle = " (required)"
	optionalTitle = " (optional)"
)

// titled appends the marker the title needs.
func titled(title string, optional bool) string {
	if optional {
		return title + optionalTitle
	}
	return title + requiredTitle
}

// modelHint is the description prefix for the two model fields.
func modelHint(provider llmProvider) string {
	if provider.Prefix == "" {
		return "LiteLLM string provider/model-id"
	}
	return "LiteLLM string " + provider.Prefix + "/<model-id>"
}

// gitStep collects the push provider, author identity, and credentials.
func (w *Wizard) gitStep(s *state.State) (*stepForm, func()) {
	if s.Git.Provider == "" {
		s.Git.Provider = "GITHUB"
	}
	// Seeded only to fill the boxes. Unasked they stay empty, and empty is
	// what leaves config.yaml's own author alone — the shipped file already
	// names Kumoss, and an install that changed it keeps what it recorded.
	if !GitAuthorFormHidden {
		if s.Git.AuthorName == "" {
			s.Git.AuthorName = "Kumoss"
		}
		if s.Git.AuthorEmail == "" {
			s.Git.AuthorEmail = "kumoss@noreply.invalid"
		}
	}
	fields := []huh.Field{
		huh.NewSelect[string]().
			Title("Git provider").
			Description("Host the core pushes branches to and opens pull requests on.").
			Options(
				huh.NewOption("GitHub", "GITHUB"),
				huh.NewOption("Azure DevOps", "AZURE_DEVOPS"),
				huh.NewOption("GitLab", "GITLAB"),
			).
			Value(&s.Git.Provider),
	}
	if !GitAuthorFormHidden {
		fields = append(fields,
			huh.NewInput().
				Title("Commit author name").
				Value(&s.Git.AuthorName).
				Validate(required),
			huh.NewInput().
				Title("Commit author email").
				Value(&s.Git.AuthorEmail).
				Validate(email))
	}
	fields = append(fields,
		huh.NewInput().
			Title(titled("Git username", true)).
			Description("GIT_USER. Blank skips credential setup.").
			Value(&s.Git.User),
		huh.NewInput().
			Title(titled("Git token", true)).
			Description("GIT_TOKEN. Personal access token for push and pull requests.").
			EchoMode(huh.EchoModePassword).
			Value(&s.Git.Token))

	form := newStepForm(newStepGroup(fields...).Title("Git"))
	return form, func() {}
}

// storageModelStep picks the storage model. Its form is hidden for now: the
// bundled RustFS is the only option wired end to end, so it is set directly.
// The other rows in storageModels stay and this form comes back with them,
// when their setup lands.
func (w *Wizard) storageModelStep(s *state.State) error {
	model := pickStorage(s)
	picked := model.Model
	form := newStepForm(
		newStepGroup(
			huh.NewSelect[string]().
				Title("Storage model").
				Description("Where Kumoss artifacts and Terraform state are kept.").
				Options(storageModelOptions()...).
				Value(&picked),
		).Title("Storage"),
	)
	if !storageModelFormHidden {
		err := w.execStep(form)
		// Picked before the next step reads it, so its fields follow this choice.
		// Kept on a back too, or stepping away to fix an earlier answer would
		// quietly revert the model.
		if err == nil || errors.Is(err, errBack) {
			s.Storage.Model = picked
		}
		return err
	}
	s.Storage.Model = storageModels[0].Model
	return nil
}

// storageModelFormHidden keeps the storage model selector off the wizard while
// only the bundled store is offered. Flip it back with the other models.
const storageModelFormHidden = true

// storageStep collects the storage model's settings.
func (w *Wizard) storageStep(s *state.State) (*stepForm, func()) {
	model := pickStorage(s)
	s.Storage.Provider = model.Provider
	if s.Storage.Bucket == "" {
		s.Storage.Bucket = "kumoss-artifacts"
	}
	// Managed state owns the bucket; repository-declared state leaves it "".
	// Azure is the exception: its backend is not ours to write, so the state
	// bucket stays blank and each repository keeps the backend it declares.
	if !model.Managed || model.Model == azureStorageModel {
		s.Storage.TerraformStateBucket = ""
	} else if s.Storage.TerraformStateBucket == "" {
		s.Storage.TerraformStateBucket = "kumoss-terraform-state"
	}
	if s.Storage.Credentials == nil {
		s.Storage.Credentials = map[string]string{}
	}
	// The bundled container's addresses are known, so they are seeded rather
	// than asked; an external store has none to guess.
	if s.Storage.EndpointURL == "" {
		s.Storage.EndpointURL = model.EndpointURL
	}
	if s.Storage.PublicEndpointURL == "" {
		s.Storage.PublicEndpointURL = model.PublicEndpointURL
	}
	// Azure has no second address to answer: the same endpoint the core calls
	// is the one browsers are signed against. Recomputed each time, so changing
	// the endpoint never leaves a stale public one behind.
	if model.Model == azureStorageModel {
		s.Storage.PublicEndpointURL = s.Storage.EndpointURL
	}
	// An S3 store keeps the public endpoint as its internal one too: the core
	// and the sidecar reach the same host the browser does.
	if model.Model == s3StorageModel {
		s.Storage.EndpointURL = s.Storage.PublicEndpointURL
	}
	// The bundled store is fully described by its defaults above: nothing left
	// to ask, only the console question follows.
	if model.Model == bundledStorageModel {
		return nil, func() {}
	}

	// Azure asks nothing but the account and its key: buckets, region and
	// endpoints all keep the defaults set above.
	if model.Model == azureStorageModel {
		accountKey := s.Storage.Credentials["STORAGE_ACCOUNT_KEY"]
		account := strings.TrimSuffix(strings.TrimPrefix(s.Storage.EndpointURL, "https://"), "."+azureStorageEndpoint)
		form := newStepForm(
			newStepGroup(
				huh.NewInput().
					Title(titled("Storage account name", false)).
					Description("The account whose key you paste next. The endpoint https://<account>.blob.core.windows.net is built from it, and download links are signed against the same address.").
					Value(&account).
					Validate(azureAccount),
				huh.NewInput().
					Title(titled("Storage account key", false)).
					Description("STORAGE_ACCOUNT_KEY. Settings → Access keys in the portal. Passed to the core container as an environment variable.").
					EchoMode(huh.EchoModePassword).
					Value(&accountKey).
					Validate(required),
			).Title("Storage — " + model.Name),
		)
		return form, func() {
			s.Storage.EndpointURL = "https://" + account + "." + azureStorageEndpoint
			s.Storage.PublicEndpointURL = s.Storage.EndpointURL
			s.Storage.Credentials["STORAGE_ACCOUNT_KEY"] = accountKey
		}
	}

	values := make([]string, len(model.Credentials))
	fields := []huh.Field{
		huh.NewInput().
			Title(titled("Artifacts bucket", false)).
			Description("Generated reports, plans and code changes.").
			Value(&s.Storage.Bucket).
			Validate(required),
	}
	// The core reads a static key pair here for S3 too: RUSTFS_ACCESS_KEY and
	// RUSTFS_SECRET_KEY. Asked before the endpoint, since that is the order the
	// two are used in.
	for i, c := range model.Credentials {
		values[i] = s.Storage.Credentials[c.Name]
		field := huh.NewInput().
			Title(titled(c.Title, false)).
			Description(c.Name + ". Written to core/.env.").
			Value(&values[i]).
			Validate(required)
		if c.Secret {
			field.EchoMode(huh.EchoModePassword)
		}
		fields = append(fields, field)
	}
	// Region and the two endpoints: the external store has no defaults to seed,
	// and the wizard asks for the browser-facing address because the signed
	// download links must point at it.
	if model.Region {
		fields = append(fields, huh.NewInput().
			Title(titled("Region", false)).
			Description("AWS region of the bucket, e.g. eu-west-1.").
			Value(&s.Storage.Region).
			Validate(required))
	}
	// The public endpoint is all the browser needs: the core's SDK calls use
	// the provider's own default host, so endpoint_url stays empty.
	fields = append(fields,
		huh.NewInput().
			Title(titled("Public endpoint URL", false)).
			Description(storageDescriptions()[1]).
			Value(&s.Storage.PublicEndpointURL).
			Validate(required),
	)

	form := newStepForm(newStepGroup(fields...).Title("Storage — " + model.Name))
	commit := func() {
		for i, c := range model.Credentials {
			s.Storage.Credentials[c.Name] = values[i]
		}
		if model.Model == s3StorageModel {
			s.Storage.EndpointURL = s.Storage.PublicEndpointURL
		}
	}
	return form, commit
}

// oneCloud rejects an empty cloud selection: without one the IaC engine gets
// no credentials, and every module that targets a cloud fails.
func oneCloud(picked []string) error {
	if len(picked) == 0 {
		return errors.New("pick at least one cloud")
	}
	return nil
}

// cloudStep opens one credential group per picked cloud; the rest stay hidden
// and their structs stay nil.
func (w *Wizard) cloudStep(s *state.State) (*stepForm, func()) {
	picked := []string{}
	for _, c := range clouds {
		if cloudPicked(s, c.Key) {
			picked = append(picked, c.Key)
		}
	}

	groups := []*stepGroup{
		newStepGroup(
			huh.NewMultiSelect[string]().
				Title("Cloud providers").
				Description("Pick the clouds your Terraform code deploys to. Next, you enter the credentials each one needs: AWS access keys, Azure service principal, GCP service-account key.").
				Options(cloudOptions()...).
				// One line per cloud, plus title, description and help bar.
				Height(len(clouds) + 5).
				Value(&picked).
				Validate(oneCloud),
		).Title("Clouds"),
	}
	for _, c := range clouds {
		groups = append(groups, cloudGroups(s, c, &picked)...)
	}
	// ensureCloud allocated every struct so the fields could be bound; drop
	// the unpicked ones so the renderer sees only real answers.
	commit := func() {
		if !selected(picked, "aws") {
			s.Cloud.AWS = nil
		}
		if !selected(picked, "azure") {
			s.Cloud.Azure = nil
		}
		if !selected(picked, "gcp") {
			s.Cloud.GCP = nil
		} else if g := s.Cloud.GCP; g != nil {
			// The two methods have their own screen, so an answer given to the
			// one that was dropped must go with it: the renderer prefers inline
			// JSON over a key file and would otherwise use a key the user moved
			// away from.
			if g.Method == "json" {
				g.KeyFile = ""
				// Store the repaired, one-line key rather than the characters
				// the terminal happened to deliver; the validator already
				// proved it normalizes.
				if key, err := normalizeKey(g.InlineJSON); err == nil {
					g.InlineJSON = key
				}
			} else {
				g.InlineJSON = ""
				// Store the path Docker will bind, not the ~ or $HOME the user
				// typed: kumoss.yaml then shows the file that is actually
				// mounted, and a later `kumoss config` diff is honest.
				g.KeyFile = state.HostPath(g.KeyFile)
			}
		}
		if !selected(picked, "oci") {
			s.Cloud.OCI = nil
		}
		if !selected(picked, "kubernetes") {
			s.Cloud.Kubernetes = nil
		}
	}
	return newStepForm(groups...), commit
}

// engineStep selects the IaC engine.
func (w *Wizard) engineStep(s *state.State) (*stepForm, func()) {
	if s.Engine.Binary == "" {
		s.Engine.Binary = "tofu"
	}
	form := newStepForm(
		newStepGroup(
			huh.NewSelect[string]().
				Title("IaC engine (IAC_BINARY variable)").
				Options(
					huh.NewOption("OpenTofu", "tofu"),
					huh.NewOption("Terraform", "terraform"),
				).
				Value(&s.Engine.Binary),
		).Title("IaC engine"),
	)
	return form, func() {}
}

// notificationsStep asks both questions in one form: the service refuses to
// start without a webhook, so enabled and the URL must not disagree. The webhook
// is its own group, hidden until the answer is Yes: huh hides groups, not
// fields, and a visible empty URL reads as a second question to answer.
func (w *Wizard) notificationsStep(s *state.State) (*stepForm, func()) {
	form := newStepForm(
		newStepGroup(
			huh.NewConfirm().
				Title("Send Slack notifications?").
				Description("services.notifications.enabled. Off leaves the notifications service idle; the core answers 503 on its endpoint.").
				Affirmative("Yes").
				Negative("No").
				Value(&s.Notifications.Enabled),
		).Title("Notifications"),
		newStepGroup(
			huh.NewInput().
				Title(titled("Slack webhook URL", false)).
				Description("SLACK_WEBHOOK_URL. Anyone holding it can post to the channel.").
				EchoMode(huh.EchoModePassword).
				Value(&s.Notifications.SlackWebhookURL).
				// Only when enabling, or "No" would still demand a webhook.
				Validate(func(v string) error {
					if s.Notifications.Enabled {
						return required(v)
					}
					return nil
				}),
		).WithHideFunc(func() bool { return notificationsWebhookHidden(s) }),
	)
	return form, func() {}
}

// notificationsWebhookHidden is the rule the form uses, kept callable so a test
// checks it without a terminal.
func notificationsWebhookHidden(s *state.State) bool { return !s.Notifications.Enabled }

// mappingStep turns the repository-mapping sidecar on and, when it is on, takes
// the prefix bare repository names are appended to. The prefix is optional: an
// empty one still resolves full https:// URLs.
func (w *Wizard) mappingStep(s *state.State) (*stepForm, func()) {
	form := newStepForm(
		newStepGroup(
			huh.NewConfirm().
				Title("Let users type a repository name instead of its URL?").
				Description("services.mapping.enabled. Useful with a single repository: `foo` becomes a full repository URL. With IaC spread over several repositories, leave it off: a full URL to another repository is rejected and users can only paste the whole https:// URL.").
				Affirmative("Yes").
				Negative("No").
				Value(&s.Mapping.Enabled),
		).Title("Repository mapping"),
		newStepGroup(
			huh.NewInput().
				Title(titled("Repository prefix", false)).
				Description("MAPPING_PREFIX_IDENTIFIER, e.g. https://github.com/my-org/ — `foo` then resolves to https://github.com/my-org/foo.git. Blank keeps full https:// URLs only.").
				Placeholder("https://github.com/my-org/").
				Value(&s.Mapping.Prefix).
				Validate(func(v string) error {
					if s.Mapping.Enabled {
						return optionalMappingPrefix(v)
					}
					return nil
				}),
		).WithHideFunc(func() bool { return mappingPrefixHidden(s) }),
	)
	return form, func() {}
}

// mappingPrefixHidden is the rule the form uses, kept callable so a test
// checks it without a terminal.
func mappingPrefixHidden(s *state.State) bool { return !s.Mapping.Enabled }

// langfuseStep takes the Langfuse project key pair. Optional: blank keeps the
// development pair docker-compose.yml provisions.
func (w *Wizard) langfuseStep(s *state.State) (*stepForm, func()) {
	form := newStepForm(
		newStepGroup(
			huh.NewInput().
				Title(titled("Langfuse public key", true)).
				Description("LANGFUSE_PUBLIC_KEY, pk-lf-…. Blank keeps the development pair. Langfuse creates the project keys on its first start only: after that, copy a pair from its UI.").
				Value(&s.Secrets.LangfusePublicKey),
			huh.NewInput().
				Title(titled("Langfuse secret key", true)).
				Description("LANGFUSE_SECRET_KEY, sk-lf-…. Written to core/.env and to langfuse-web's own file, or the core's traces are refused.").
				EchoMode(huh.EchoModePassword).
				Value(&s.Secrets.LangfuseSecretKey),
		).Title("Langfuse"),
	)
	return form, func() {}
}

func cloudOptions() []huh.Option[string] {
	opts := make([]huh.Option[string], len(clouds))
	for i, c := range clouds {
		opts[i] = huh.NewOption(c.Name, c.Key)
	}
	return opts
}

// cloudGroups builds the credential groups for one cloud, all hidden unless the
// cloud is picked. Most clouds need a single group; GCP asks its question over
// two, so a cloud contributes a slice.
func cloudGroups(s *state.State, c cloud, picked *[]string) []*stepGroup {
	var gs []*stepGroup
	switch c.Key {
	case "aws":
		gs = []*stepGroup{awsGroup(s)}
	case "azure":
		gs = []*stepGroup{azureGroup(s)}
	case "gcp":
		gs = gcpGroups(s)
	case "oci":
		gs = []*stepGroup{ociGroup(s)}
	case "kubernetes":
		gs = []*stepGroup{kubernetesGroup(s)}
	}
	for _, g := range gs {
		own := g.hidden
		g.WithHideFunc(func() bool {
			if !selected(*picked, c.Key) {
				return true
			}
			return own != nil && own()
		})
	}
	return gs
}

// awsProfileName and awsStaticKey are the rules the form uses, kept callable
// so a test checks them without a terminal. Each method demands its own
// credential and leaves the other method's fields alone: both sets are on the
// same screen, and CloudVars writes only the ones the chosen method uses.
func awsProfileName(a *state.AWSAuth, v string) error {
	if a.Method != "profile" {
		return nil
	}
	return required(v)
}

func awsStaticKey(a *state.AWSAuth, v string) error {
	if a.Method == "profile" {
		return nil
	}
	return required(v)
}

// awsProfileMethod offers the named-profile method in the form. It is off: the
// mount cannot serve the method's most common shape. An SSO profile resolves
// its access token from a cache under the container's own HOME
// (/home/kumoss/.aws/sso/cache), a path no AWS_* variable can move, while the
// mount lands on ContainerAWSProfile — so the profile parses and then fails to
// authenticate. Only static keys are asked for until the mount lands on the
// container's ~/.aws.
//
// Nothing behind the option was removed: awsProfileName, the profile field,
// the ~/.aws mount in IACMounts and the profile branch of CloudVars all stay,
// and flipping this back turns the method on again.
const awsProfileMethod = false

func awsGroup(s *state.State) *stepGroup {
	a := ensureCloud(s, "aws").(*state.AWSAuth)
	if !awsProfileMethod {
		// The only method on offer, and the one CloudVars then writes. Set
		// here too, or a state file recorded before this was switched off
		// would keep a method the form no longer shows.
		a.Method = "static"
	}

	var fields []huh.Field
	if awsProfileMethod {
		fields = append(fields, huh.NewSelect[string]().
			Title("AWS authentication").
			Options(
				huh.NewOption("Static access keys", "static"),
				huh.NewOption("Named profile", "profile"),
			).
			Value(&a.Method))
	}
	fields = append(fields,
		// The mirror of the profile name below: CloudVars writes the static
		// keys only for the static method, so under a named profile they are
		// on screen but unused, and demanding them would block a setup that
		// authenticates entirely from the mounted ~/.aws.
		// Not masked: AWS_ACCESS_KEY_ID is an identifier, like the tenant and
		// client ids beside Azure's secret, and reading it back is how a
		// mistyped key is caught. Only the secret below is hidden.
		huh.NewInput().
			TitleFunc(func() string { return titled("Access key id", a.Method == "profile") }, &a.Method).
			Description("AWS_ACCESS_KEY_ID").
			Value(&a.AccessKey).
			Validate(func(v string) error { return awsStaticKey(a, v) }),
		huh.NewInput().
			TitleFunc(func() string { return titled("Secret access key", a.Method == "profile") }, &a.Method).
			Description("AWS_SECRET_ACCESS_KEY").
			EchoMode(huh.EchoModePassword).
			Value(&a.SecretKey).
			Validate(func(v string) error { return awsStaticKey(a, v) }),
		huh.NewInput().
			Title(titled("Region", false)).
			Description("AWS_REGION. Required.").
			Value(&a.Region),
	)
	if awsProfileMethod {
		// Optional only while the other method is picked: the named-profile
		// method has nothing without it. A blank name mounts no ~/.aws and
		// writes no AWS_* file paths, so the engine would quietly fall back to
		// the container's own empty credential chain.
		fields = append(fields, huh.NewInput().
			TitleFunc(func() string { return titled("Profile name", a.Method != "profile") }, &a.Method).
			Description("AWS_PROFILE. For the named-profile method; mounts ~/.aws read-only.").
			Value(&a.Profile).
			Validate(func(v string) error { return awsProfileName(a, v) }))
	}
	return newStepGroup(fields...).Title("AWS")
}

func azureGroup(s *state.State) *stepGroup {
	a := ensureCloud(s, "azure").(*state.AzureAuth)
	return newStepGroup(
		huh.NewInput().Title(titled("Tenant id", false)).Description("ARM_TENANT_ID").Value(&a.TenantID),
		huh.NewInput().Title(titled("Client id", false)).Description("ARM_CLIENT_ID").Value(&a.ClientID),
		huh.NewInput().Title(titled("Client secret", false)).Description("ARM_CLIENT_SECRET").
			EchoMode(huh.EchoModePassword).Value(&a.ClientSecret),
	).Title("Azure")
}

// gcpKeyFileExample is the path gcloud writes its application default
// credentials to, shown as the placeholder so the answer's shape is obvious.
const gcpKeyFileExample = "$HOME/.config/gcloud/application_default_credentials.json"

// gcpGroups asks for the Google Cloud credential over two screens: the method
// first, then the one field that method needs. huh hides groups and not fields,
// so each answer is its own group and the unpicked one stays hidden.
func gcpGroups(s *state.State) []*stepGroup {
	a := ensureCloud(s, "gcp").(*state.GCPAuth)
	if a.Method == "" {
		a.Method = "json"
	}
	method := newStepGroup(
		huh.NewSelect[string]().
			Title("Google Cloud credentials").
			Description("Inline JSON needs no file mount; a key file is mounted read-only into the iac container.").
			Options(
				huh.NewOption("Service-account JSON (paste it)", "json"),
				huh.NewOption("Service-account key file path", "file"),
			).
			Value(&a.Method),
	).Title("Google Cloud")

	inline := newStepGroup(
		huh.NewInput().
			Title(titled("Service-account JSON", false)).
			Description("GOOGLE_CREDENTIALS. The whole key, pasted. It stays in services/iac/.env, never in kumoss.yaml.").
			EchoMode(huh.EchoModePassword).
			Value(&a.InlineJSON).
			Validate(func(v string) error {
				if a.Method == "json" {
					return jsonKey(v)
				}
				return nil
			}),
	).Title("Google Cloud").WithHideFunc(func() bool { return a.Method != "json" })

	file := newStepGroup(
		huh.NewInput().
			Title(titled("Service-account key file path", false)).
			Description("GOOGLE_APPLICATION_CREDENTIALS. Host path, mounted read-only into the iac container. Typically " + gcpKeyFileExample + ".").
			Placeholder(gcpKeyFileExample).
			Value(&a.KeyFile).
			Validate(func(v string) error {
				if a.Method == "file" {
					return credentialFile(v)
				}
				return nil
			}),
	).Title("Google Cloud").WithHideFunc(func() bool { return a.Method != "file" })

	return []*stepGroup{method, inline, file}
}

func ociGroup(s *state.State) *stepGroup {
	a := ensureCloud(s, "oci").(*state.OCIAuth)
	return newStepGroup(
		huh.NewInput().
			Title(titled("OCI config file path", false)).
			Description("OCI_CONFIG_FILE. Host path, mounted read-only into the iac container.").
			Value(&a.ConfigPath),
	).Title("Oracle Cloud")
}

func kubernetesGroup(s *state.State) *stepGroup {
	a := ensureCloud(s, "kubernetes").(*state.KubernetesAuth)
	return newStepGroup(
		huh.NewInput().
			Title(titled("Kubeconfig path", false)).
			Description("KUBE_CONFIG_PATH. Host path, mounted read-only into the iac container.").
			Value(&a.KubeconfigPath),
	).Title("Kubernetes")
}

// storageDescriptions are the two endpoint hints, kept together so the form and
// its test read the same words. The first is where the core writes, the second
// what a browser downloads from: the same store, reached two ways.
func storageDescriptions() [2]string {
	return [2]string{
		"In-cluster address the core writes to, e.g. http://object-storage:9000. Use a host address only if the core can reach it.",
		"Browser-facing address of the same store, e.g. http://localhost:9000 through the proxy. Download links are signed against it, so it must serve the same bucket.",
	}
}

// pickStorage preselects the storage model row from the stored discriminator.
func pickStorage(s *state.State) *storageModel {
	if m := storageModelByName(s.Storage.Model); m != nil {
		return m
	}
	return &storageModels[0]
}

// storageModelOptions is the storage select, one row per model.
func storageModelOptions() []huh.Option[string] {
	opts := make([]huh.Option[string], 0, len(storageModels))
	for _, m := range storageModels {
		opts = append(opts, huh.NewOption(m.Name, m.Model))
	}
	return opts
}

// The optional LLM knobs are pointers so "unanswered" and "zero" stay apart:
// nil keeps the repo's value. These four convert to and from the form's input.

func knobFloat(v *float64) string {
	if v == nil {
		return ""
	}
	return strconv.FormatFloat(*v, 'g', -1, 64)
}

func knobInt(v *int) string {
	if v == nil {
		return ""
	}
	return strconv.Itoa(*v)
}

// parseKnobFloat returns nil for a blank box, and for junk Validate already
// refused — only reachable when the form was cancelled.
func parseKnobFloat(s string) *float64 {
	s = strings.TrimSpace(s)
	if s == "" {
		return nil
	}
	f, err := strconv.ParseFloat(s, 64)
	if err != nil {
		return nil
	}
	return &f
}

func parseKnobInt(s string) *int {
	s = strings.TrimSpace(s)
	if s == "" {
		return nil
	}
	n, err := strconv.Atoi(s)
	if err != nil {
		return nil
	}
	return &n
}

// bundledStorageModel is the discriminator for the RustFS container Kumoss
// ships. It is the only storage model with a console to offer.
const bundledStorageModel = state.StorageBundled

// azureStorageModel is the Azure Storage Account. Its endpoint is the one
// answer it needs: the core derives the account name from it and signs its
// download links against it, so public_endpoint_url is the same value.
const azureStorageModel = state.StorageExternalAzure

// azureStorageEndpoint is the host every Azure storage account answers on.
const azureStorageEndpoint = "blob.core.windows.net"

// s3StorageModel is the external S3-compatible store. It asks for the keys, the
// region and the public endpoint; the core reaches the provider's own host.
const s3StorageModel = state.StorageExternalS3

// rustfsDefaultKey is what RustFS uses when the variables are absent. Seeded
// rather than left blank: the container falls back to it either way, so a
// blank answer would make the core and the container disagree silently.
const rustfsDefaultKey = "rustfsadmin"

// storageConsoleStep offers the bundled store's web console. Default on: it is
// the only way to browse the buckets Kumoss writes, and the override publishes
// it on loopback only.
func (w *Wizard) storageConsoleStep(s *state.State) error {
	if s.Storage.Model != bundledStorageModel {
		return errSkip
	}
	if StorageConsoleFormHidden {
		// Not asked: on, with the keys the container already defaults to.
		// Leaving the pair empty is what selects them — the sample carries
		// the container's own values, and writing anything else here would
		// make the core and the console disagree.
		s.Storage.ConsoleEnabled = true
		return errSkip
	}
	// A fresh install has no answer stored, and the default is yes.
	enabled := true
	if s.Storage.ConsoleEnabled || s.Secrets.RustFSAccessKey != "" {
		enabled = s.Storage.ConsoleEnabled
	}
	form := newStepForm(
		newStepGroup(
			huh.NewConfirm().
				Title("Enable the RustFS web console?").
				Description("Browse the artifact bucket at http://localhost:9001/rustfs/console/. Published on loopback only; the core itself uses the S3 API on 9000.").
				Affirmative("Enable").
				Negative("Leave it off").
				Value(&enabled),
		).Title("Storage console"),
	)
	err := w.execStep(form)
	if err == nil || errors.Is(err, errBack) {
		s.Storage.ConsoleEnabled = enabled
	}
	return err
}

// consoleKeyValidators enforce the lengths RustFS needs. Below them the S3 API
// still accepts the credential, so the core works and only the console breaks:
// its sign-in goes through STS AssumeRole, which RustFS refuses with
// "action not allowed" rather than an authentication error. Measured against
// rustfs 1.0.6 — a 2-character access key or a 7-character secret key fails,
// 3 and 8 pass.
func consoleKeyValidators() (access, secret func(string) error) {
	return minLen(3, "RustFS refuses the console sign-in below this, while the S3 API still works"),
		minLen(8, "RustFS refuses the console sign-in below this, while the S3 API still works")
}

// storageConsoleKeysStep asks the credentials the console signs in with. The
// same pair must reach the container and the core, or the core's presigned
// URLs are signed with keys RustFS does not accept.
func (w *Wizard) storageConsoleKeysStep(s *state.State) (*stepForm, func()) {
	access := firstNonEmpty(s.Secrets.RustFSAccessKey, rustfsDefaultKey)
	secret := firstNonEmpty(s.Secrets.RustFSSecretKey, rustfsDefaultKey)
	validateAccess, validateSecret := consoleKeyValidators()
	form := newStepForm(
		newStepGroup(
			huh.NewInput().
				Title(titled("Console access key", false)).
				Description("RUSTFS_ACCESS_KEY, 3 characters or more. Written to the container and mirrored into core/.env.").
				Value(&access).
				Validate(validateAccess),
			huh.NewInput().
				Title(titled("Console secret key", false)).
				Description("RUSTFS_SECRET_KEY, 8 characters or more. Change both before anyone else can reach the console.").
				EchoMode(huh.EchoModePassword).
				Value(&secret).
				Validate(validateSecret),
		).Title("Storage console credentials"),
	)
	commit := func() {
		s.Secrets.RustFSAccessKey = access
		s.Secrets.RustFSSecretKey = secret
	}
	return form, commit
}
