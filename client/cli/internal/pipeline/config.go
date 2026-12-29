// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package pipeline

import (
	"bytes"
	"context"
	"fmt"
	"io"
	"os"
	"slices"
	"sort"
	"strings"

	"github.com/InditexTech/kumoss/client/cli/internal/docker"
	"github.com/InditexTech/kumoss/client/cli/internal/home"
	"github.com/InditexTech/kumoss/client/cli/internal/render"
	"github.com/InditexTech/kumoss/client/cli/internal/state"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
)

// ConfigOptions is the resolved input to RunConfig.
type ConfigOptions struct {
	Home home.Home
	// Section is the name of the one section to edit.
	Section string

	UI SectionUI
	// Confirm asks before writing. Tests pass a stub; nil asks nothing and
	// writes, since the command always confirms first.
	Confirm func(diff string) (bool, error)

	// Docker is the stack. nil builds the real runner; tests inject a stub.
	Docker docker.Runner
	Out    io.Writer
	Warn   io.Writer
	// Verbose streams compose's output instead of hiding it behind a spinner.
	Verbose bool
}

// RunConfig reopens one section, shows what would change with the secrets
// masked, and on confirmation writes the files and recreates only the
// containers that read them.
func RunConfig(ctx context.Context, opts ConfigOptions) error {
	section := SectionByName(opts.Section)
	if section == nil {
		return fmt.Errorf("unknown section %q", opts.Section)
	}
	if _, err := os.Stat(opts.Home.StateFile()); err != nil {
		return fmt.Errorf("no install at %s; run kumoss init first", opts.Home.Root)
	}
	out := opts.Out
	if out == nil {
		out = io.Discard
	}

	old, err := state.Load(opts.Home.StateFile())
	if err != nil {
		return err
	}
	s := old.Copy()

	// The sections read the values the env files hold, not the empty yaml
	// fields: the tokens and the cloud answers only live there. A kept token
	// carries over unchanged, so the diff shows only what this edit changes.
	paths := envPaths(opts.Home)
	existing, _ := render.LoadSecrets(paths)
	render.Fill(s, existing, nil)
	render.Fill(old, existing, nil)
	render.FillCloud(s, paths)
	render.FillCloud(old, paths)
	fillEnvOnly(s, paths)
	fillEnvOnly(old, paths)
	// services.mapping.enabled lives in config.yaml, and that file decides it:
	// seeded onto both, the form opens on what is running and the diff shows
	// only what this edit changes.
	doc := configDoc(opts.Home.ConfigYAML())
	seedMapping(s, doc)
	seedMapping(old, doc)

	// A state change does not migrate what is already stored, and the new
	// backend would look empty. Say so before asking, not after writing.
	t := ui.New(out, nil)
	if section.Name == "storage" {
		if t.Rich {
			t.Print(t.Theme.Callout.BorderForeground(t.Theme.P.Warn).Render(
				t.Theme.Warn.Render(ui.SymWarn+" Changing the state backend does not migrate the existing state.")+"\n"+
					t.Theme.Muted.Render("Terraform will not find it in the new backend and will offer to create everything again.")) + "\n\n")
		} else {
			fmt.Fprintln(out, "Warning: changing the state backend does not migrate the existing state.")
			fmt.Fprintln(out, "Terraform will not find it in the new backend and will offer to create everything again.")
		}
	}

	if err := section.Ask(opts.UI, s); err != nil {
		return err
	}

	// Rotation is the one edit whose effect the diff cannot show: the tokens
	// are masked there, and the new values do not exist yet. Name them, and
	// what rotating costs, before asking to write.
	if rotated := rotatedTokens(old, s); len(rotated) > 0 {
		if t.Rich {
			t.Print(t.Note("warn", "regenerating", strings.Join(rotated, ", ")))
			t.Print(t.Theme.Muted.Render("  Each new value is written to core/.env and to the sidecar's own file, and both containers are recreated with it.\n"+
				"  Any other client still holding an old token is refused until it is updated.") + "\n\n")
		} else {
			fmt.Fprintf(out, "Regenerating %s.\n", strings.Join(rotated, ", "))
			fmt.Fprintln(out, "Each new value is written to core/.env and to the sidecar's own file, and both containers are recreated with it.")
			fmt.Fprintln(out, "Any other client still holding an old token is refused until it is updated.")
		}
	}

	// Same gate as init: the service refuses to boot without a webhook.
	if s.Notifications.Enabled && s.Notifications.SlackWebhookURL == "" {
		s.Notifications.Enabled = false
		warn(opts.Warn, "notifications disabled: no Slack webhook URL given")
	}

	// The key set comes from the env files on disk, not the repo's samples:
	// config edits an install that is already there, so it must work offline.
	env := &render.Env{Samples: localSamples(paths)}
	envBefore := env.Files(paths, old.Copy())
	envAfter := env.Files(paths, s)

	// Render everything first: a diff with a half-built file is worse than none.
	stateBefore, err := state.Render(old)
	if err != nil {
		return err
	}
	stateAfter, err := state.Render(s)
	if err != nil {
		return err
	}
	// Render from the config.yaml the user actually runs, not the shipped
	// copy: overlay keeps every key the forms do not own, so seeding it from
	// the defaults would revert the hand-edited ones — including oidc, whose
	// blank issuer_url turns authentication off.
	raw, err := os.ReadFile(opts.Home.ConfigYAML())
	if err != nil {
		return fmt.Errorf("read %s: %w", opts.Home.ConfigYAML(), err)
	}
	configBefore, err := render.RenderConfig(raw, old)
	if err != nil {
		return err
	}
	configAfter, err := render.RenderConfig(raw, s)
	if err != nil {
		return err
	}

	// The override carries the credential mounts, so a cloud edit has to
	// rewrite it. Without the new mount, a recreated container still lacks the
	// credential file its env var points at.
	overrideBefore, err := renderCompose(opts.Home, old, false)
	if err != nil {
		return err
	}
	overrideAfter, err := renderCompose(opts.Home, s, false)
	if err != nil {
		return err
	}

	// A changed definition widens the list; it never narrows it. Replacing it
	// outright dropped the section's own services whenever allServices did not
	// name them: a first Langfuse key pair changes langfuse-web's definition,
	// and langfuse-web was the one container left running on the old one.
	recreate := section.Services
	if !sameDefinition(opts.Home, s, old) {
		recreate = union(section.Services, allServices)
	}

	diff := diffReport(
		[]fileDiff{
			{opts.Home.StateFile(), string(stateBefore), string(stateAfter)},
			{opts.Home.ConfigYAML(), string(configBefore), string(configAfter)},
			{paths.Core, string(render.RenderEnvFile(envBefore[paths.Core])), string(render.RenderEnvFile(envAfter[paths.Core]))},
			{paths.IAC, string(render.RenderEnvFile(envBefore[paths.IAC])), string(render.RenderEnvFile(envAfter[paths.IAC]))},
			{paths.Notifications, string(render.RenderEnvFile(envBefore[paths.Notifications])), string(render.RenderEnvFile(envAfter[paths.Notifications]))},
			{paths.Mapping, string(render.RenderEnvFile(envBefore[paths.Mapping])), string(render.RenderEnvFile(envAfter[paths.Mapping]))},
			{opts.Home.ComposeOverride(), string(overrideBefore), string(overrideAfter)},
		}, recreate)

	if opts.Confirm != nil {
		ok, err := opts.Confirm(diff)
		if err != nil {
			return err
		}
		if !ok {
			t.Print(t.Note("info", "", "Aborted; nothing was written."))
			return nil
		}
	} else {
		t.Print(t.Diff(diff))
	}

	if err := state.Save(opts.Home.StateFile(), s); err != nil {
		return err
	}
	if err := render.WriteConfig(opts.Home.ConfigYAML(), configAfter); err != nil {
		return err
	}
	if err := env.Write(paths, s); err != nil {
		return err
	}
	// The console block in the override points at this file, so it has to
	// exist before the containers come back up.
	if s.Storage.ConsoleEnabled {
		if err := render.WriteObjectStorageEnv(opts.Home.ObjectStorageEnv(), s); err != nil {
			return err
		}
	}
	// Same reason: the override's langfuse-web block names this file.
	if s.Secrets.LangfusePublicKey != "" {
		if err := render.WriteLangfuseEnv(opts.Home.LangfuseEnv(), s); err != nil {
			return err
		}
	}
	if string(overrideBefore) != string(overrideAfter) {
		// Only when the mounts changed: the override may hold host-certs
		// wiring this command never asked about, and rewriting it wholesale
		// would silently drop that.
		if err := os.WriteFile(opts.Home.ComposeOverride(), overrideAfter, 0o644); err != nil {
			return err
		}
	}

	c := opts.Docker
	if c == nil {
		c = docker.NewCompose(opts.Home)
	}
	// A container whose definition changed only starts with the new one when
	// it is force-recreated: `up -d` compares the service definition, and a
	// rewritten env_file or mount is not part of it. Only a home with a compose
	// file has a stack to recreate; an interrupted init may have none, and a
	// missing file would make compose fail after the edits were already written.
	if _, err := os.Stat(opts.Home.ComposeFile()); err == nil {
		// And only a stack that is up has containers to replace. `up -d
		// --force-recreate` would otherwise start the ones this edit touched,
		// turning a config change on a stopped install into a partial start
		// nobody asked for. A failed ps is left to Recreate to report, since
		// a daemon that cannot answer is a problem either way.
		switch running, err := runningServices(ctx, c); {
		case err == nil && len(running) == 0:
			if t.Rich {
				t.Print(t.Note("ok", "", "Wrote the files. The stack is not running, so nothing was recreated."))
				t.Print(t.Hint("", "start it with them using", "kumoss run"))
				return nil
			}
			_, err = fmt.Fprintf(out, "Wrote the files. The stack is not running, so nothing was recreated; `kumoss run` starts it with them.\n")
			return err
		default:
			err := t.RunSteps(ctx, []ui.Step{{
				Title: "Recreate " + strings.Join(recreate, ", "),
				Run: func(ctx context.Context, w io.Writer) error {
					defer withOutput(c, w)()
					return c.Recreate(ctx, recreate...)
				},
			}}, ui.StepOptions{Verbose: opts.Verbose, Raw: opts.Warn})
			if err != nil {
				return err
			}
		}
	}
	if t.Rich {
		t.Print(t.Note("ok", "", "Wrote the files and recreated "+strings.Join(recreate, ", ")+"."))
		return nil
	}
	_, err = fmt.Fprintf(out, "Wrote the files and recreated %v.\n", recreate)
	return err
}

// runningServices is the stack's containers that are up, so an edit on a
// stopped install does not start one.
func runningServices(ctx context.Context, c docker.Runner) ([]string, error) {
	rows, err := c.PS(ctx)
	if err != nil {
		return nil, err
	}
	var out []string
	for _, r := range rows {
		if r.State == "running" {
			out = append(out, r.Service)
		}
	}
	return out, nil
}

// localSamples reads the key set from the env files already on disk, so a
// section edit needs no network. The values are dropped on purpose: they must
// not override what the state holds, and the keys are all that matters.
func localSamples(p render.EnvPaths) *render.Samples {
	local := func(path string) *render.Sample {
		vars := render.ReadEnv(path)
		keys := make([]string, 0, len(vars))
		for k := range vars {
			keys = append(keys, k)
		}
		sort.Strings(keys)
		s := &render.Sample{}
		for _, k := range keys {
			s.Vars = append(s.Vars, render.Var{Key: k})
		}
		return s
	}
	return &render.Samples{Core: local(p.Core), IAC: local(p.IAC), Notifications: local(p.Notifications), Mapping: local(p.Mapping)}
}

// fillEnvOnly restores what kumoss.yaml cannot hold: the values its yaml:"-"
// fields drop that LoadSecrets and FillCloud do not cover. Without it, editing
// one section rewrites all three .env files with those values blank, erasing
// the LLM key, the Git credentials, the storage key and the webhook.
func fillEnvOnly(s *state.State, p render.EnvPaths) {
	core := render.ReadEnv(p.Core)
	iac := render.ReadEnv(p.IAC)
	s.Git.User = first(s.Git.User, core["GIT_USER"])
	s.Git.Token = first(s.Git.Token, core["GIT_TOKEN"])
	// Everything the file holds, minus the keys a state field of its own owns:
	// the credential maps are keyed by whatever is in the file, and the
	// renderer merges them last, so a swept-up copy outranks the field. That
	// is how a token cleared for rotation came back unchanged.
	s.LLM.Credentials = fillFrom(s.LLM.Credentials, core, render.ReservedCoreKeys())
	s.Storage.Credentials = fillFrom(s.Storage.Credentials, core, render.ReservedCoreKeys())
	s.Storage.BackendCredentials = fillFrom(s.Storage.BackendCredentials, iac, render.ReservedIACKeys())
	s.Engine.Binary = first(s.Engine.Binary, iac["IAC_BINARY"])
	s.Notifications.SlackWebhookURL = first(s.Notifications.SlackWebhookURL, render.ReadEnv(p.Notifications)["SLACK_WEBHOOK_URL"])
	s.Mapping.Prefix = first(s.Mapping.Prefix, render.ReadEnv(p.Mapping)["MAPPING_PREFIX_IDENTIFIER"])
}

// fillFrom copies the env vars m does not already hold, so a key the user
// cleared on purpose in this run stays cleared.
func fillFrom(m, vars map[string]string, reserved []string) map[string]string {
	if len(vars) == 0 {
		return m
	}
	if m == nil {
		m = map[string]string{}
	}
	for k, v := range vars {
		if slices.Contains(reserved, k) {
			continue
		}
		if _, ok := m[k]; !ok {
			m[k] = v
		}
	}
	return m
}

func first(a, b string) string {
	if a != "" {
		return a
	}
	return b
}

// allServices is every container whose definition the override can change.
// Searxng and the databases are not configurable, so they are left alone. It
// is the floor of a recreate, not the whole of it: see union below.
var allServices = []string{"core", "iac", "notifications"}

// union is the services of both lists, in order and without repeats.
func union(a, b []string) []string {
	out := append([]string{}, a...)
	for _, s := range b {
		if !slices.Contains(out, s) {
			out = append(out, s)
		}
	}
	return out
}

// sameDefinition reports whether the answers that change a container's
// definition are unchanged. Anything the override or the service env files
// feed needs the containers replaced, not merely restarted: compose keeps a
// container whose definition it considers identical.
func sameDefinition(h home.Home, a, b *state.State) bool {
	return fmt.Sprint(iacMounts(h, a)) == fmt.Sprint(iacMounts(h, b)) &&
		a.Engine.Binary == b.Engine.Binary &&
		(a.Secrets.LangfusePublicKey != "") == (b.Secrets.LangfusePublicKey != "")
}

// fileDiff is one generated file, before and after the edit.
type fileDiff struct {
	path, before, after string
}

// diffReport lists the lines that differ per file, with every secret masked.
// Unchanged files are named as such, so "nothing changed" is visible too.
func diffReport(files []fileDiff, services []string) string {
	var b bytes.Buffer
	for _, f := range files {
		if f.before == f.after {
			fmt.Fprintf(&b, "%s: unchanged\n", f.path)
			continue
		}
		fmt.Fprintf(&b, "%s:\n", f.path)
		writeDiff(&b, f.before, f.after)
	}
	fmt.Fprintf(&b, "\nRecreate: %v\n", services)
	return b.String()
}

// writeDiff prints the changed lines. Lines are paired by key and compared as
// rendered text, so a changed key shows both sides and a removed one shows as
// a "-". Only the printed copy is masked: masking first would hide a rotated
// secret behind two identical <redacted> lines.
func writeDiff(w io.Writer, before, after string) {
	old := map[string]string{}
	var order []string
	for _, line := range strings.Split(strings.TrimRight(before, "\n"), "\n") {
		if _, seen := old[keyOf(line)]; !seen {
			order = append(order, keyOf(line))
		}
		old[keyOf(line)] = line
	}
	for _, line := range strings.Split(strings.TrimRight(after, "\n"), "\n") {
		key := keyOf(line)
		was, existed := old[key]
		delete(old, key)
		if existed && was == line {
			continue
		}
		if existed {
			fmt.Fprintf(w, "- %s\n", maskLine(was))
		}
		fmt.Fprintf(w, "+ %s\n", maskLine(line))
	}
	for _, key := range order {
		if was, ok := old[key]; ok {
			fmt.Fprintf(w, "- %s\n", maskLine(was))
		}
	}
}
