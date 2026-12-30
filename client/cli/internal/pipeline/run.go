// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package pipeline

import (
	"context"
	"fmt"
	"io"
	"os"
	"sort"
	"strings"
	"time"

	"github.com/InditexTech/kumoss/client/cli/internal/docker"
	"github.com/InditexTech/kumoss/client/cli/internal/home"
	"github.com/InditexTech/kumoss/client/cli/internal/state"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
)

// RunOptions is the resolved input to RunStack.
type RunOptions struct {
	Home home.Home
	// Docker is the stack. nil builds the real runner; tests inject a stub.
	Docker docker.Runner
	// Foreground keeps `up` attached: logs stream until Ctrl-C, which also
	// stops the stack.
	Foreground bool
	// Verbose streams compose's output instead of hiding it behind spinners.
	Verbose bool
	Out     io.Writer
	// Err receives compose's raw output when it is shown. nil is stderr.
	Err io.Writer
}

// RunStack starts an already-configured stack. It writes nothing: the files
// are init's and config's to produce, and run only checks they agree with the
// recorded answers before handing the stack to compose.
func RunStack(ctx context.Context, opts RunOptions) error {
	out := opts.Out
	if out == nil {
		out = io.Discard
	}

	s, problems, err := startCheck(opts.Home)
	if err != nil {
		return err
	}

	t := ui.New(out, nil)
	if len(problems) > 0 {
		t.Print(renderProblems(t, problems))
		return fmt.Errorf("%s", plural(len(problems), "problem", "problems")+" found; the stack was not started")
	}

	runner := opts.Docker
	if runner == nil {
		runner = docker.NewCompose(opts.Home)
	}

	rows, err := runner.PS(ctx)
	if err != nil {
		return fmt.Errorf("docker compose ps: %w", err)
	}

	// No containers means no images either, on a first run or after a down.
	// It is the only path that pays for a pull.
	plan := startPlan{foreground: opts.Foreground}
	if len(rows) == 0 {
		plan.pull = true
		if !t.Rich {
			fmt.Fprintln(out, "No containers yet; pulling the images.")
		}
	} else {
		// Compose compares the service definition, not the bytes of a mounted
		// file, so an edited config.yaml or .env needs the containers replaced.
		stale := staleFiles(opts.Home, rows)
		for _, line := range stale {
			t.Print(t.Note("warn", "recreating", line))
		}
		plan.recreate = len(stale) > 0
	}
	unready, err := startStack(ctx, t, runner, plan, opts.Verbose, opts.Err)
	if err != nil {
		return err
	}
	if opts.Foreground {
		return nil
	}
	t.Print(renderStarted(t, s, unready))
	return nil
}

// renderProblems lists what blocks the run, each with the command that fixes
// it. Values are already masked by the checks that produced them.
// startCheck is what run checks before it hands the stack to compose: the
// recorded answers, and the problems the generated files have against them.
func startCheck(h home.Home) (*state.State, []Problem, error) {
	exists, err := state.StateFileExist(h.StateFile())
	if err != nil {
		return nil, nil, err
	}
	if !exists {
		// Without the recorded answers there is nothing to reconcile the
		// generated files against, so run cannot vouch for what it would start.
		return nil, nil, fmt.Errorf("no %s: run kumoss init first", h.StateFile())
	}
	s, err := state.Load(h.StateFile())
	if err != nil {
		return nil, nil, err
	}
	return s, Preflight(h, s), nil
}

// Startable is run's check as one error, for a caller that cannot print the
// whole list: nil when the stack can start, else what is missing and the
// command that fixes it.
func Startable(h home.Home) error {
	_, problems, err := startCheck(h)
	if err != nil || len(problems) == 0 {
		return err
	}
	msg := problems[0].Message
	if problems[0].Fix != "" {
		msg += "; fix with " + problems[0].Fix
	}
	if n := len(problems); n > 1 {
		msg += fmt.Sprintf(" (and %s more: kumoss run lists them)", plural(n-1, "problem", "problems"))
	}
	return fmt.Errorf("%s", msg)
}

func renderProblems(t *ui.Term, problems []Problem) string {
	var b strings.Builder
	for _, p := range problems {
		if t.Rich {
			b.WriteString(t.Note("err", "", p.Message))
		} else {
			b.WriteString("- " + p.Message + "\n")
		}
	}
	b.WriteString("\n")
	for _, fix := range fixes(problems) {
		b.WriteString(t.Hint("fix with: "+fix, "fix with", fix))
	}
	return b.String()
}

// fixes is the deduplicated command list, in the order the problems appeared,
// so two blank LLM variables do not print the same line twice.
func fixes(problems []Problem) []string {
	var out []string
	seen := map[string]bool{}
	for _, p := range problems {
		if p.Fix == "" || seen[p.Fix] {
			continue
		}
		seen[p.Fix] = true
		out = append(out, p.Fix)
	}
	return out
}

// plural renders a count with the right noun.
func plural(n int, one, many string) string {
	if n == 1 {
		return fmt.Sprintf("%d %s", n, one)
	}
	return fmt.Sprintf("%d %s", n, many)
}

// generatedFiles maps each generated file to the services that mount it. The
// override is listed for both: a rewritten mount block changes the definition
// of every service it touches.
func generatedFiles(h home.Home) map[string][]string {
	return map[string][]string{
		h.ConfigYAML():                {"core"},
		h.CoreEnv():                   {"core"},
		h.ServiceEnv("iac"):           {"iac"},
		h.ServiceEnv("notifications"): {"notifications"},
		// The mapping sidecar reads its prefix and its bearer token from its
		// own file, so a prefix edit or a rotation needs that container
		// replaced, not merely started with the one it was created from.
		h.ServiceEnv("mapping"): {"mapping"},
		// object-storage too: the override turns the console on and
		// publishes its port, so a rewrite changes that service as well.
		h.ComposeOverride():  {"core", "iac", "object-storage"},
		h.ObjectStorageEnv(): {"object-storage"},
	}
}

// staleFiles names the generated files newer than a container that mounts
// them, so the caller can replace those containers rather than start them.
// Sorted, or a map walk would reorder the report between runs.
func staleFiles(h home.Home, rows []docker.PS) []string {
	created := map[string]time.Time{}
	for _, r := range rows {
		if !r.CreatedAt.IsZero() {
			created[r.Service] = r.CreatedAt.Time
		}
	}
	var stale []string
	for path, services := range generatedFiles(h) {
		info, err := os.Stat(path)
		if err != nil {
			continue
		}
		for _, service := range services {
			if at, ok := created[service]; ok && info.ModTime().After(at) {
				stale = append(stale, fmt.Sprintf("%s changed after %s was created", path, service))
			}
		}
	}
	sort.Strings(stale)
	return stale
}
