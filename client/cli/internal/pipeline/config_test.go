// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package pipeline

import (
	"bytes"
	"context"
	"fmt"
	"gopkg.in/yaml.v3"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/InditexTech/kumoss/client/cli/internal/home"
	"github.com/InditexTech/kumoss/client/cli/internal/render"
	"github.com/InditexTech/kumoss/client/cli/internal/state"
	"github.com/InditexTech/kumoss/client/cli/internal/tui"
)

// A rewritten mount block changes the service definition, so the container has
// to be replaced, not just restarted. Anything that leaves the definition
// alone keeps the narrower recreate list.
func TestSameDefinitionFollowsTheMounts(t *testing.T) {
	h := home.Home{Root: "/home/u/.kumoss"}
	base := &state.State{Engine: state.Engine{Binary: "tofu"}}

	if !sameDefinition(h, base, base.Copy()) {
		t.Error("an unchanged state reported a different definition")
	}

	withKey := base.Copy()
	withKey.Cloud.GCP = &state.GCPAuth{Method: "file", KeyFile: "/keys/sa.json"}
	if sameDefinition(h, base, withKey) {
		t.Error("a new credential mount left the definition unchanged")
	}

	otherEngine := base.Copy()
	otherEngine.Engine.Binary = "terraform"
	if sameDefinition(h, base, otherEngine) {
		t.Error("a new IaC engine left the definition unchanged")
	}
}

// stubSection is a SectionUI whose section leaves the state untouched, so a
// test can assert on what RunConfig carried over before the form opened.
type stubSection struct{}

func (stubSection) LLM(*state.State) error           { return nil }
func (stubSection) Git(*state.State) error           { return nil }
func (stubSection) Cloud(*state.State) error         { return nil }
func (stubSection) Engine(*state.State) error        { return nil }
func (stubSection) Storage(*state.State) error       { return nil }
func (stubSection) Mapping(*state.State) error       { return nil }
func (stubSection) Langfuse(*state.State) error      { return nil }
func (stubSection) Notifications(*state.State) error { return nil }
func (stubSection) RotateSecrets([]Secret) ([]string, error) {
	return nil, nil
}

// Every value the yaml drops must be read back from the env files before the
// section runs, or the write that follows erases it. Editing one section used
// to clear the LLM key, the Git token, the cloud credentials and the webhook.
// to clear the LLM key, the Git token, the cloud credentials and the webhook.
func TestConfigKeepsTheValuesTheYamlCannotHold(t *testing.T) {
	h := home.Home{Root: t.TempDir()}
	for _, dir := range []string{h.ConfigDir(), h.CoreDir(), h.ServicesDir("iac"), h.ServicesDir("notifications")} {
		if err := os.MkdirAll(dir, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	saved := &state.State{
		LLM:           state.LLM{Model: "anthropic/claude", Credentials: map[string]string{"ANTHROPIC_API_KEY": "llm-key"}},
		Git:           state.Git{Provider: "GITHUB", User: "me", Token: "git-token"},
		Cloud:         state.Cloud{AWS: &state.AWSAuth{Method: "static", AccessKey: "AKIA", SecretKey: "aws-secret"}},
		Notifications: state.Notifications{Enabled: true, SlackWebhookURL: "https://hooks.slack.test/x"},
		Storage:       state.Storage{Provider: "rustfs", Credentials: map[string]string{"STORAGE_ACCOUNT_KEY": "storage-key"}},
		Secrets:       state.Secrets{IACToken: "iac-token", NotificationsToken: "notif-token"},
	}
	if err := state.Save(h.StateFile(), saved); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(h.ConfigExample(), []byte("llm:\n  model: repo\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(h.ConfigYAML(), []byte("llm:\n  model: repo\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	// A minimal compose file: the recreate runs `docker compose up` for real.
	if err := os.WriteFile(h.ComposeFile(), []byte("services:\n  core:\n    image: busybox\n  iac:\n    image: busybox\n  notifications:\n    image: busybox\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(h.ComposeOverride(), []byte("services:\n  core:\n    image: busybox\n  iac:\n    image: busybox\n  notifications:\n    image: busybox\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	env := &render.Env{}
	if err := env.Write(envPaths(h), saved.Copy()); err != nil {
		t.Fatal(err)
	}

	var shown string
	if err := RunConfig(context.Background(), ConfigOptions{
		Home:    h,
		Section: "git",
		UI:      stubSection{},
		Docker:  &stubDocker{},
		Confirm: func(diff string) (bool, error) {
			shown = diff
			return true, nil
		},
		Warn: io.Discard,
		Out:  io.Discard,
	}); err != nil {
		t.Fatalf("RunConfig: %v", err)
	}

	// The preview must not invent changes: the before side is the state the
	// files actually hold, so an untouched section shows every file unchanged.
	for _, want := range []string{"kumoss.yaml: unchanged", "config/config.yaml: unchanged"} {
		if !strings.Contains(shown, want) {
			t.Errorf("preview does not report %q:\n%s", want, shown)
		}
	}
	for _, leaked := range []string{"llm-key", "git-token", "aws-secret", "storage-key"} {
		if strings.Contains(shown, leaked) {
			t.Errorf("preview leaks %q:\n%s", leaked, shown)
		}
	}

	core := render.ReadEnv(h.CoreEnv())
	for _, c := range []struct{ key, want string }{
		{"ANTHROPIC_API_KEY", "llm-key"},
		{"GIT_USER", "me"},
		{"GIT_TOKEN", "git-token"},
		{"STORAGE_ACCOUNT_KEY", "storage-key"},
	} {
		if core[c.key] != c.want {
			t.Errorf("%s = %q, want %q", c.key, core[c.key], c.want)
		}
	}
	iac := render.ReadEnv(h.ServiceEnv("iac"))
	if iac["AWS_ACCESS_KEY_ID"] != "AKIA" || iac["AWS_SECRET_ACCESS_KEY"] != "aws-secret" {
		t.Errorf("cloud credentials lost: %q / %q", iac["AWS_ACCESS_KEY_ID"], iac["AWS_SECRET_ACCESS_KEY"])
	}
	if got := render.ReadEnv(h.ServiceEnv("notifications"))["SLACK_WEBHOOK_URL"]; got != "https://hooks.slack.test/x" {
		t.Errorf("webhook = %q, want the saved one", got)
	}
	after, err := state.Load(h.StateFile())
	if err != nil {
		t.Fatal(err)
	}
	if !after.Notifications.Enabled {
		t.Error("notifications were disabled by editing another section")
	}
}

// A section edit must not revert the hand-edited keys the forms never ask
// about. Rendering from the shipped defaults reset oidc.issuer_url to its blank
// value, which turns authentication off.
func TestConfigKeepsTheHandEditedConfig(t *testing.T) {
	h := home.Home{Root: t.TempDir()}
	for _, dir := range []string{h.ConfigDir(), h.CoreDir(), h.ServicesDir("iac"), h.ServicesDir("notifications")} {
		if err := os.MkdirAll(dir, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	saved := &state.State{
		LLM:     state.LLM{Model: "anthropic/claude", SmallModel: "anthropic/haiku"},
		Git:     state.Git{Provider: "GITHUB", AuthorName: "Me", AuthorEmail: "me@example.com"},
		Storage: state.Storage{Provider: "rustfs", Bucket: "kumoss"},
	}
	if err := state.Save(h.StateFile(), saved); err != nil {
		t.Fatal(err)
	}
	// The shipped file, as init leaves it in config.yaml.example.
	shipped := "llm:\n  model: repo\noidc:\n  issuer_url: \"\"\n  client_id: \"\"\nservices:\n  mapping:\n    enabled: false\n"
	if err := os.WriteFile(h.ConfigExample(), []byte(shipped), 0o600); err != nil {
		t.Fatal(err)
	}
	// What the user actually runs, with auth turned on by hand.
	edited := "llm:\n  model: anthropic/claude\n  model_list:\n    - model_name: fast\noidc:\n  issuer_url: https://login.example.com\n  client_id: kumoss\nservices:\n  mapping:\n    enabled: true\n"
	if err := os.WriteFile(h.ConfigYAML(), []byte(edited), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(h.ComposeFile(), []byte("services:\n  core:\n    image: busybox\n  iac:\n    image: busybox\n  notifications:\n    image: busybox\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(h.ComposeOverride(), []byte("services: {}\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := (&render.Env{}).Write(envPaths(h), saved.Copy()); err != nil {
		t.Fatal(err)
	}

	var shown string
	if err := RunConfig(context.Background(), ConfigOptions{
		Home:    h,
		Section: "git",
		UI:      stubSection{},
		Docker:  &stubDocker{},
		Confirm: func(diff string) (bool, error) { shown = diff; return true, nil },
		Warn:    io.Discard,
		Out:     io.Discard,
	}); err != nil {
		t.Fatalf("RunConfig: %v", err)
	}

	got, err := os.ReadFile(h.ConfigYAML())
	if err != nil {
		t.Fatal(err)
	}
	for _, want := range []string{
		"issuer_url: https://login.example.com",
		"client_id: kumoss",
		"model_name: fast",
		"enabled: true",
	} {
		if !strings.Contains(string(got), want) {
			t.Errorf("config.yaml lost %q:\n%s", want, got)
		}
	}
	if strings.Contains(shown, "issuer_url") {
		t.Errorf("the preview claimed an oidc change:\n%s", shown)
	}
}

// localSamples must take its key set from the files on disk. A key the built-in
// fallback list does not know would otherwise be dropped by the next write.
func TestLocalSamplesKeepEveryKeyOnDisk(t *testing.T) {
	dir := t.TempDir()
	p := render.EnvPaths{
		Core:          filepath.Join(dir, "core.env"),
		IAC:           filepath.Join(dir, "iac.env"),
		Notifications: filepath.Join(dir, "notif.env"),
	}
	if err := os.WriteFile(p.Core, []byte("A=1\nHAND_ADDED_KEY=v\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	s := localSamples(p)
	if s.Core == nil || len(s.Core.Vars) != 2 {
		t.Fatalf("core sample = %+v, want the two keys on disk", s.Core)
	}
	if s.Core.Vars[1].Key != "HAND_ADDED_KEY" {
		t.Errorf("sample dropped the local key: %+v", s.Core.Vars)
	}
	// Values are dropped: they must not override what the state holds.
	for _, v := range s.Core.Vars {
		if v.Value != "" {
			t.Errorf("%s kept the sample value %q", v.Key, v.Value)
		}
	}
}

// Every secret value must be gone from the report, while the key survives so
// the user can tell which one changed.
func TestDiffReportMasksSecrets(t *testing.T) {
	before := "KUMOSS_IAC_TOKEN=aaaa\nGIT_USER=me\nKUMOSS_SQL_DATABASE_URL=postgres://u:hunter2@db/x\n"
	after := "KUMOSS_IAC_TOKEN=bbbb\nGIT_USER=you\nKUMOSS_SQL_DATABASE_URL=postgres://u:hunter2@db/x\n"

	got := diffReport([]fileDiff{{path: "core/.env", before: before, after: after}}, []string{"core"})

	for _, leaked := range []string{"aaaa", "bbbb", "hunter2"} {
		if strings.Contains(got, leaked) {
			t.Errorf("report leaks %q:\n%s", leaked, got)
		}
	}
	if !strings.Contains(got, "- GIT_USER=me") || !strings.Contains(got, "+ GIT_USER=you") {
		t.Errorf("report does not show the non-secret change:\n%s", got)
	}
	if !strings.Contains(got, "Recreate: [core]") {
		t.Errorf("report does not name the containers to recreate:\n%s", got)
	}
}

// A rotated secret must show that its key changed without showing either
// value, and a dropped key must show as a removal rather than vanish.
func TestDiffReportShowsSecretRotationAndRemovals(t *testing.T) {
	before := "KUMOSS_IAC_TOKEN=aaaa\nGIT_USER=me\nSLACK_WEBHOOK_URL=https://hooks/x\n"
	after := "KUMOSS_IAC_TOKEN=bbbb\nGIT_USER=me\n"

	got := diffReport([]fileDiff{{path: "core/.env", before: before, after: after}}, nil)

	for _, leaked := range []string{"aaaa", "bbbb", "hooks/x"} {
		if strings.Contains(got, leaked) {
			t.Errorf("report leaks %q:\n%s", leaked, got)
		}
	}
	for _, want := range []string{"- KUMOSS_IAC_TOKEN=" + maskValue, "+ KUMOSS_IAC_TOKEN=" + maskValue, "- SLACK_WEBHOOK_URL=" + maskValue} {
		if !strings.Contains(got, want) {
			t.Errorf("report does not show %q:\n%s", want, got)
		}
	}
}

// An untouched file is named, so "nothing changed" is visible rather than a
// blank screen.
func TestDiffReportNamesUnchangedFiles(t *testing.T) {
	got := diffReport([]fileDiff{{path: "kumoss.yaml", before: "a: 1\n", after: "a: 1\n"}}, nil)
	if !strings.Contains(got, "kumoss.yaml: unchanged") {
		t.Errorf("report = %q, want the unchanged file named", got)
	}
}

// The registry is the source of truth for the recreate table, so a wrong
// service name would silently recreate nothing.
func TestSectionsMapToTheContainersThatReadThem(t *testing.T) {
	want := map[string]string{
		"llm":    "core",
		"git":    "core",
		"cloud":  "iac",
		"engine": "iac",
		// object-storage: the console answer changes its own definition.
		"storage": "core iac object-storage",
		// langfuse-web: the key pair is part of its definition.
		"mapping":       "core mapping",
		"langfuse":      "core langfuse-web",
		"notifications": "core notifications",
		// mapping: its bearer token is one of the three this section rotates.
		"secrets": "core iac notifications mapping",
	}
	// Checked against the full list: a section the wizard hides keeps its
	// entry, so turning its forms back on brings a correct mapping with it.
	byName := map[string]Section{}
	for _, s := range allSections {
		byName[s.Name] = s
	}
	for name, services := range want {
		s, ok := byName[name]
		if !ok {
			t.Errorf("section %q missing", name)
			continue
		}
		if got := strings.Join(s.Services, " "); got != services {
			t.Errorf("%s recreates %q, want %q", name, got, services)
		}
	}
	if len(allSections) != len(want) {
		t.Errorf("registry has %d sections, want %d", len(allSections), len(want))
	}
}

// A section whose forms are hidden has nothing to reopen, so `kumoss config`
// must not offer it: it would show a diff of no changes and recreate
// containers for an edit that never happened.
func TestHiddenSectionsAreNotOffered(t *testing.T) {
	for name, hidden := range map[string]bool{
		"mapping":  tui.MappingFormHidden,
		"langfuse": tui.LangfuseFormHidden,
	} {
		if got := SectionByName(name) != nil; got == hidden {
			t.Errorf("section %q offered = %v, want %v", name, got, !hidden)
		}
	}
	// Every other section is still there.
	for _, name := range []string{"llm", "git", "cloud", "engine", "storage", "notifications", "secrets"} {
		if SectionByName(name) == nil {
			t.Errorf("section %q is missing from the registry", name)
		}
	}
}

// A cloud edit that adds a credential file must also write the mount that
// carries it into the container. The env var pointed at a path that nothing
// mounted, and recreating the container could not fix a missing mount.
func TestConfigCloudEditWritesTheNewMount(t *testing.T) {
	h := home.Home{Root: t.TempDir()}
	for _, dir := range []string{h.ConfigDir(), h.CoreDir(), h.ServicesDir("iac"), h.ServicesDir("notifications")} {
		if err := os.MkdirAll(dir, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	saved := &state.State{
		LLM:     state.LLM{Model: "anthropic/claude"},
		Git:     state.Git{Provider: "GITHUB"},
		Storage: state.Storage{Provider: "rustfs"},
	}
	if err := state.Save(h.StateFile(), saved); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(h.ConfigYAML(), []byte("llm:\n  model: anthropic/claude\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(h.ComposeFile(), []byte("services:\n  core:\n    image: busybox\n  iac:\n    image: busybox\n  notifications:\n    image: busybox\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	// The override init wrote: no mounts yet.
	if err := os.WriteFile(h.ComposeOverride(), []byte("services:\n  core:\n    image: busybox\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := (&render.Env{}).Write(envPaths(h), saved.Copy()); err != nil {
		t.Fatal(err)
	}

	var shown string
	if err := RunConfig(context.Background(), ConfigOptions{
		Home:    h,
		Section: "cloud",
		UI:      gcpKeySection{keyFile: "/keys/sa.json"},
		Docker:  &stubDocker{},
		Confirm: func(diff string) (bool, error) { shown = diff; return true, nil },
		Warn:    io.Discard,
		Out:     io.Discard,
	}); err != nil {
		t.Fatalf("RunConfig: %v", err)
	}

	override, err := os.ReadFile(h.ComposeOverride())
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(override), "/keys") {
		t.Errorf("override has no mount for the new key file:\n%s", override)
	}
	if !strings.Contains(shown, "compose.override.yml") || strings.Contains(shown, "compose.override.yml: unchanged") {
		t.Errorf("the preview does not show the override change:\n%s", shown)
	}
}

// gcpKeySection adds a GCP key file in the cloud form, the edit the override
// has to carry as a mount.
type gcpKeySection struct {
	stubSection
	keyFile string
}

func (s gcpKeySection) Cloud(st *state.State) error {
	st.Cloud.GCP = &state.GCPAuth{Method: "file", KeyFile: s.keyFile}
	return nil
}

// An interrupted init can leave a home with no compose file. The edits are
// written first, so a compose call after them would fail on the missing file
// and report an error for a change that did land.
func TestConfigSkipsRecreateWithoutAComposeFile(t *testing.T) {
	h := home.Home{Root: t.TempDir()}
	for _, dir := range []string{h.ConfigDir(), h.CoreDir(), h.ServicesDir("iac"), h.ServicesDir("notifications")} {
		if err := os.MkdirAll(dir, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	saved := &state.State{
		LLM:     state.LLM{Model: "anthropic/claude"},
		Git:     state.Git{Provider: "GITHUB"},
		Storage: state.Storage{Provider: "rustfs"},
	}
	if err := state.Save(h.StateFile(), saved); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(h.ConfigYAML(), []byte("llm:\n  model: anthropic/claude\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := (&render.Env{}).Write(envPaths(h), saved.Copy()); err != nil {
		t.Fatal(err)
	}

	var out bytes.Buffer
	if err := RunConfig(context.Background(), ConfigOptions{
		Home:    h,
		Section: "git",
		UI:      stubSection{},
		Confirm: func(string) (bool, error) { return true, nil },
		Warn:    io.Discard,
		Out:     &out,
	}); err != nil {
		t.Fatalf("RunConfig: %v", err)
	}
	if !strings.Contains(out.String(), "recreated") {
		t.Errorf("RunConfig did not report the write: %q", out.String())
	}
}

// Enabling the console from `kumoss config storage` has to write the container's
// credential file too, or the override references a file that is not there.
func TestRunConfigWritesTheObjectStorageEnv(t *testing.T) {
	h, st := configured(t)
	if err := state.Save(h.StateFile(), st); err != nil {
		t.Fatalf("Save: %v", err)
	}
	ui := &consoleSection{}
	if err := RunConfig(context.Background(), ConfigOptions{
		Home: h, Section: "storage", UI: ui, Docker: &stubDocker{},
		Out: io.Discard, Warn: io.Discard,
	}); err != nil {
		t.Fatalf("RunConfig: %v", err)
	}

	raw, err := os.ReadFile(h.ObjectStorageEnv())
	if err != nil {
		t.Fatalf("object-storage.env was not written: %v", err)
	}
	if !strings.Contains(string(raw), "RUSTFS_ACCESS_KEY=ak") {
		t.Errorf("object-storage.env lacks the console key:\n%s", raw)
	}
}

// consoleSection is a UI whose storage section turns the console on.
type consoleSection struct{ stubSection }

func (consoleSection) Storage(s *state.State) error {
	s.Storage.Model = "bundled"
	s.Storage.ConsoleEnabled = true
	s.Secrets.RustFSAccessKey = "ak"
	s.Secrets.RustFSSecretKey = "sk"
	return nil
}

// disablingSection answers No to the mapping question, as a user turning the
// service off would.
type disablingSection struct{ stubSection }

func (disablingSection) Mapping(s *state.State) error {
	s.Mapping.Enabled = false
	return nil
}

// Turning the service off has to reach config.yaml, which is the file the core
// reads. It did not: only a turned-on answer was written, so `kumoss run`
// reported a drift and named a fix that could not resolve it.
func TestConfigMappingOffReachesConfigYAMLAndClearsTheDrift(t *testing.T) {
	if tui.MappingFormHidden {
		t.Skip("the mapping section is not offered")
	}
	h, s := configured(t)
	// An install with the service on, in both files.
	write(t, h.ConfigYAML(), strings.Replace(configuredConfigYAML,
		"  mapping:\n    enabled: false", "  mapping:\n    enabled: true", 1))
	s.Mapping = state.Mapping{Enabled: true, Prefix: "https://github.com/my-org/"}
	if err := state.Save(h.StateFile(), s); err != nil {
		t.Fatal(err)
	}

	if err := RunConfig(context.Background(), ConfigOptions{
		Home:    h,
		Section: "mapping",
		UI:      disablingSection{},
		Docker:  &stubDocker{},
		Confirm: func(string) (bool, error) { return true, nil },
		Warn:    io.Discard,
		Out:     io.Discard,
	}); err != nil {
		t.Fatalf("RunConfig: %v", err)
	}

	got, err := os.ReadFile(h.ConfigYAML())
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(got), "enabled: false") {
		t.Errorf("config.yaml still enables mapping:\n%s", got)
	}
	after, err := state.Load(h.StateFile())
	if err != nil {
		t.Fatal(err)
	}
	if problems := Preflight(h, after); len(problems) != 0 {
		t.Errorf("the drift survived the edit:\n%s", messages(problems))
	}
}

// kumoss.yaml holds a plain bool, so an install written before the mapping
// section existed is indistinguishable from a deliberate No. config.yaml is
// the file that decides, so the form opens on what it says — otherwise the
// first edit of any section would switch a running service off.
func TestConfigSeedsMappingFromConfigYAML(t *testing.T) {
	doc := map[string]any{"services": map[string]any{"mapping": map[string]any{"enabled": true}}}
	s := &state.State{}
	seedMapping(s, doc)
	if !s.Mapping.Enabled {
		t.Error("the file's true did not reach the state")
	}
	seedMapping(s, map[string]any{"services": map[string]any{"mapping": map[string]any{"enabled": false}}})
	if s.Mapping.Enabled {
		t.Error("the file's false did not reach the state")
	}
	// A file with no such key, or none at all, leaves the answer alone.
	s.Mapping.Enabled = true
	seedMapping(s, nil)
	seedMapping(s, map[string]any{"services": map[string]any{}})
	if !s.Mapping.Enabled {
		t.Error("a missing key overwrote the recorded answer")
	}
}

// The wizard no longer asks about repository mapping, so a first install
// leaves the sidecar off: resolving a bare name against a prefix is a choice
// to make in config.yaml. An install that already enables it keeps it, which
// seedMapping is responsible for.
func TestFreshStateLeavesMappingOff(t *testing.T) {
	if freshState().Mapping.Enabled {
		t.Error("a fresh install starts with mapping on")
	}
	s := freshState()
	seedMapping(s, map[string]any{"services": map[string]any{"mapping": map[string]any{"enabled": true}}})
	if !s.Mapping.Enabled {
		t.Error("an install that enables mapping had it switched off")
	}
}

// rotatingSection selects every token the secrets section offers.
type rotatingSection struct {
	stubSection
	offered []string
}

func (r *rotatingSection) RotateSecrets(found []Secret) ([]string, error) {
	var keys []string
	for _, s := range found {
		r.offered = append(r.offered, s.Key)
		keys = append(keys, s.Key)
	}
	return keys, nil
}

// `kumoss config secrets` is the only path that rotates, and it rotates all
// three bearer tokens: the mapping one is generated like the others and the
// core refuses to boot when the pair disagrees. It says which ones it is
// regenerating, since the diff masks them and the new values do not exist yet.
func TestConfigSecretsRotatesTheThreeTokensAndSaysSo(t *testing.T) {
	h, s := configured(t)
	if err := state.Save(h.StateFile(), s); err != nil {
		t.Fatal(err)
	}
	// The mapping token is in core/.env too, which is where LoadSecrets reads.
	write(t, h.ServiceEnv("notifications"), "KUMOSS_NOTIFICATIONS_TOKEN=shared-notifications\n")
	write(t, h.CoreEnv(), "ANTHROPIC_API_KEY=sk-test\nKUMOSS_IAC_TOKEN=shared-iac\n"+
		"KUMOSS_MAPPING_TOKEN=shared-mapping\nKUMOSS_NOTIFICATIONS_TOKEN=shared-notifications\n")

	ui := &rotatingSection{}
	var out strings.Builder
	if err := RunConfig(context.Background(), ConfigOptions{
		Home:    h,
		Section: "secrets",
		UI:      ui,
		Docker:  &stubDocker{},
		Confirm: func(string) (bool, error) { return true, nil },
		Warn:    io.Discard,
		Out:     &out,
	}); err != nil {
		t.Fatalf("RunConfig: %v", err)
	}

	for _, key := range []string{"KUMOSS_IAC_TOKEN", "KUMOSS_NOTIFICATIONS_TOKEN", "KUMOSS_MAPPING_TOKEN"} {
		if !slices.Contains(ui.offered, key) {
			t.Errorf("%s was not offered for rotation", key)
		}
		if !strings.Contains(out.String(), key) {
			t.Errorf("%s was rotated without saying so:\n%s", key, out.String())
		}
	}

	core := render.ReadEnv(h.CoreEnv())
	pairs := map[string]string{
		"KUMOSS_IAC_TOKEN":           h.ServiceEnv("iac"),
		"KUMOSS_NOTIFICATIONS_TOKEN": h.ServiceEnv("notifications"),
		"KUMOSS_MAPPING_TOKEN":       h.ServiceEnv("mapping"),
	}
	for key, sidecar := range pairs {
		got := core[key]
		if got == "" || strings.HasPrefix(got, "shared-") {
			t.Errorf("%s in core/.env = %q, want a fresh value", key, got)
		}
		if side := render.ReadEnv(sidecar)[key]; side != got {
			t.Errorf("%s = %q in core/.env and %q in %s; the sidecar rejects every call",
				key, got, side, sidecar)
		}
	}
}

// The credential maps are refilled from the files on disk, and the renderer
// merges them last, so anything swept into them outranks the state field that
// owns it. The keys those fields own have to stay out: a cloud variable the
// user moved away from would otherwise be written back from the backend map,
// and the SDK prefers a static key to the profile that replaced it.
func TestFillEnvOnlyLeavesTheReservedKeysToTheirOwnFields(t *testing.T) {
	h := home.Home{Root: t.TempDir()}
	if err := h.Ensure(); err != nil {
		t.Fatal(err)
	}
	write(t, h.CoreEnv(), "ANTHROPIC_API_KEY=sk-test\nKUMOSS_IAC_TOKEN=old-iac\n"+
		"GIT_TOKEN=ghp-old\nSTORAGE_ACCOUNT_KEY=storage-key\n")
	write(t, h.ServiceEnv("iac"), "KUMOSS_IAC_TOKEN=old-iac\nIAC_BINARY=tofu\n"+
		"AWS_ACCESS_KEY_ID=AKIAOLD\nTF_VAR_hand_added=kept\n")

	s := &state.State{}
	fillEnvOnly(s, envPaths(h))

	// What the maps are for: a credential with no field of its own, whatever
	// its name, survives an edit of another section.
	for key, want := range map[string]string{"ANTHROPIC_API_KEY": "sk-test"} {
		if got := s.LLM.Credentials[key]; got != want {
			t.Errorf("LLM.Credentials[%q] = %q, want %q", key, got, want)
		}
	}
	if got := s.Storage.Credentials["STORAGE_ACCOUNT_KEY"]; got != "storage-key" {
		t.Errorf("STORAGE_ACCOUNT_KEY = %q, want it carried over", got)
	}
	if got := s.Storage.BackendCredentials["TF_VAR_hand_added"]; got != "kept" {
		t.Errorf("a hand-added backend key = %q, want it carried over", got)
	}

	for _, key := range []string{"KUMOSS_IAC_TOKEN", "GIT_TOKEN"} {
		if _, ok := s.LLM.Credentials[key]; ok {
			t.Errorf("%s was swept into LLM.Credentials, where it outranks its own field", key)
		}
	}
	for _, key := range []string{"KUMOSS_IAC_TOKEN", "IAC_BINARY", "AWS_ACCESS_KEY_ID"} {
		if _, ok := s.Storage.BackendCredentials[key]; ok {
			t.Errorf("%s was swept into BackendCredentials, where it outranks s.Cloud", key)
		}
	}
}

// langfuseSection answers the Langfuse question with a key pair, which is what
// turns the override's langfuse block on.
type langfuseSection struct{ stubSection }

func (langfuseSection) Langfuse(s *state.State) error {
	s.Secrets.LangfusePublicKey = "pk-lf-mine"
	s.Secrets.LangfuseSecretKey = "sk-lf-mine"
	return nil
}

// A changed definition widens the recreate list; it must never narrow it.
// Replacing the section's services with allServices dropped the ones it does
// not name, and a first Langfuse key pair is exactly that case: it changes
// langfuse-web's definition, and langfuse-web was the container left running
// on the old one.
func TestConfigRecreatesTheSectionsOwnServicesToo(t *testing.T) {
	if tui.LangfuseFormHidden {
		t.Skip("the langfuse section is not offered")
	}
	h, s := configured(t)
	if err := state.Save(h.StateFile(), s); err != nil {
		t.Fatal(err)
	}
	d := &stubDocker{running: []string{"core", "iac", "langfuse-web"}}

	if err := RunConfig(context.Background(), ConfigOptions{
		Home:    h,
		Section: "langfuse",
		UI:      langfuseSection{},
		Docker:  d,
		Confirm: func(string) (bool, error) { return true, nil },
		Warn:    io.Discard,
		Out:     io.Discard,
	}); err != nil {
		t.Fatalf("RunConfig: %v", err)
	}

	for _, want := range SectionByName("langfuse").Services {
		if !slices.Contains(d.recreated, want) {
			t.Errorf("recreated %v, want it to include %q", d.recreated, want)
		}
	}
	// And still the broad set, since the definition did change.
	for _, want := range allServices {
		if !slices.Contains(d.recreated, want) {
			t.Errorf("recreated %v, want it to include %q", d.recreated, want)
		}
	}
	if len(d.recreated) != len(slices.Compact(slices.Sorted(slices.Values(d.recreated)))) {
		t.Errorf("recreated %v lists a service twice", d.recreated)
	}
}

// A stopped install has no container to replace, and `up -d --force-recreate`
// would start the ones this edit touched: a config change is not a request to
// bring the stack up.
func TestConfigDoesNotStartAStoppedStack(t *testing.T) {
	h, s := configured(t)
	if err := state.Save(h.StateFile(), s); err != nil {
		t.Fatal(err)
	}
	d := &stubDocker{} // nothing running

	var out bytes.Buffer
	if err := RunConfig(context.Background(), ConfigOptions{
		Home:    h,
		Section: "git",
		UI:      stubSection{},
		Docker:  d,
		Confirm: func(string) (bool, error) { return true, nil },
		Warn:    io.Discard,
		Out:     &out,
	}); err != nil {
		t.Fatalf("RunConfig: %v", err)
	}

	if d.recreated != nil {
		t.Errorf("recreated %v on a stopped stack", d.recreated)
	}
	if !strings.Contains(out.String(), "not running") {
		t.Errorf("the output does not say why nothing was recreated: %q", out.String())
	}
	// The edit still landed.
	if _, err := os.Stat(h.StateFile()); err != nil {
		t.Errorf("the state file is gone: %v", err)
	}
}

// Editing one section must not touch KUMOSS_SQL_DATABASE_URL. The value comes
// from the env sample on a fresh install, and `kumoss config` renders from the
// files on disk with their values dropped, so a key no state field owns is
// written blank — which emptied the URL and left the core unable to reach
// Postgres after an unrelated edit. The URL is kept whole, not rebuilt, so an
// install pointed at its own Postgres keeps that host.
func TestConfigKeepsTheDatabaseURL(t *testing.T) {
	const url = "postgresql://postgres:secretpw@db.internal:5432/kumoss"
	h, s := configured(t)
	if err := state.Save(h.StateFile(), s); err != nil {
		t.Fatal(err)
	}
	write(t, h.CoreEnv(), "ANTHROPIC_API_KEY=sk-test\nKUMOSS_IAC_TOKEN=shared-iac\n"+
		"KUMOSS_MAPPING_TOKEN=shared-mapping\nKUMOSS_SQL_DATABASE_URL="+url+"\n")

	if err := RunConfig(context.Background(), ConfigOptions{
		Home:    h,
		Section: "git",
		UI:      stubSection{},
		Docker:  &stubDocker{},
		Confirm: func(string) (bool, error) { return true, nil },
		Warn:    io.Discard,
		Out:     io.Discard,
	}); err != nil {
		t.Fatalf("RunConfig: %v", err)
	}

	if got := render.ReadEnv(h.CoreEnv())["KUMOSS_SQL_DATABASE_URL"]; got != url {
		t.Errorf("KUMOSS_SQL_DATABASE_URL = %q, want %q", got, url)
	}
}

// union is what keeps a changed definition from narrowing the recreate list.
// The integration case for it is a Langfuse edit, which is not reachable while
// that section is hidden, so the rule is pinned here too.
func TestUnionKeepsBothListsWithoutRepeats(t *testing.T) {
	got := union([]string{"core", "langfuse-web"}, allServices)
	want := []string{"core", "langfuse-web", "iac", "notifications"}
	if strings.Join(got, " ") != strings.Join(want, " ") {
		t.Errorf("union = %v, want %v", got, want)
	}
	if got := union(nil, allServices); strings.Join(got, " ") != strings.Join(allServices, " ") {
		t.Errorf("union(nil, all) = %v, want %v", got, allServices)
	}
}

// legacyStateYAML is a kumoss.yaml from before the limits left the state
// file: it still records max_output_tokens and timeout.
const legacyStateYAML = `schema_version: 1
llm:
  model: anthropic/claude-sonnet-5
  small_model: anthropic/claude-haiku-4-5
  max_output_tokens: 32000
  timeout: 600
git:
  provider: GITHUB
storage:
  provider: RUSTFS
  bucket: kumoss-artifacts
  terraform_state_bucket: kumoss-terraform-state
notifications:
  enabled: false
mapping:
  enabled: false
`

// tunedConfigYAML is the same install's config.yaml, with the two limits
// lowered by hand.
const tunedConfigYAML = `llm:
  model: anthropic/claude-sonnet-5
  small_model: anthropic/claude-haiku-4-5
  max_output_tokens: 16000
  timeout: 300
git:
  provider: GITHUB
  author_name: Kumoss
  author_email: kumoss@noreply.invalid
storage:
  provider: RUSTFS
  bucket: kumoss-artifacts
  terraform_state_bucket: kumoss-terraform-state
services:
  notifications:
    enabled: false
  mapping:
    enabled: false
  iac:
    endpoint: http://iac:8082
`

// The wizard stopped asking for the completion cap and the call timeout, so
// an install that was asked must not keep answering. Loaded from a legacy
// kumoss.yaml they were written back over a config.yaml tuned by hand, and
// `kumoss run` reported the difference as drift whose named fix, `kumoss
// config llm`, reopens a form without those fields.
func TestLegacyLimitsDoNotOverwriteATunedConfig(t *testing.T) {
	h, _ := configured(t)
	write(t, h.StateFile(), legacyStateYAML)
	write(t, h.ConfigYAML(), tunedConfigYAML)

	s, err := state.Load(h.StateFile())
	if err != nil {
		t.Fatal(err)
	}
	if s.LLM.MaxOutputTokens != nil || s.LLM.Timeout != nil {
		t.Fatalf("the limits were loaded: %v / %v", s.LLM.MaxOutputTokens, s.LLM.Timeout)
	}

	raw, err := os.ReadFile(h.ConfigYAML())
	if err != nil {
		t.Fatal(err)
	}
	out, err := render.RenderConfig(raw, s)
	if err != nil {
		t.Fatal(err)
	}
	var doc map[string]any
	if err := yaml.Unmarshal(out, &doc); err != nil {
		t.Fatal(err)
	}
	llm, _ := doc["llm"].(map[string]any)
	if fmt.Sprint(llm["max_output_tokens"]) != "16000" || fmt.Sprint(llm["timeout"]) != "300" {
		t.Errorf("rendered limits = %v / %v, want the file's 16000 / 300", llm["max_output_tokens"], llm["timeout"])
	}

	if problems := Preflight(h, s); len(problems) != 0 {
		t.Errorf("the tuned file was reported as drift:\n%s", messages(problems))
	}
}
