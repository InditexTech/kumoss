// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package pipeline

import (
	"context"
	"fmt"
	"io"
	"os"
	"slices"
	"strings"
	"time"

	"github.com/InditexTech/kumoss/client/cli/internal/docker"
	"github.com/InditexTech/kumoss/client/cli/internal/state"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
)

// healthTimeout bounds the wait for the containers to settle. Past it the
// stack is still up, so a slow service is reported, not treated as a failure.
const healthTimeout = 3 * time.Minute

// healthPoll is how often the wait asks compose for the containers again.
var healthPoll = 2 * time.Second

// startPlan is what starting the stack involves: the steps differ between a
// first run, a plain restart and a recreate.
type startPlan struct {
	pull       bool
	recreate   bool
	foreground bool
	// pullErr and upErr wrap the step errors, so init can keep naming the
	// step that failed ("pull images: …") the way it always did.
	pullErr, upErr string
}

// startStack pulls and starts the stack behind spinners on a terminal, and
// waits for the containers to settle; plain output streams compose the way it
// always did and does not wait. It returns the containers that did not settle
// in time, which the caller reports.
func startStack(ctx context.Context, t *ui.Term, runner docker.Runner, plan startPlan, verbose bool, raw io.Writer) ([]docker.PS, error) {
	if raw == nil {
		raw = os.Stderr
	}
	wrap := func(prefix string, err error) error {
		if err == nil || prefix == "" {
			return err
		}
		return fmt.Errorf("%s: %w", prefix, err)
	}
	var steps []ui.Step
	if plan.pull {
		steps = append(steps, ui.Step{Title: "Pull the images", Run: func(ctx context.Context, w io.Writer) error {
			defer withOutput(runner, w)()
			return wrap(plan.pullErr, runner.Pull(ctx))
		}})
	}
	if plan.foreground {
		// Attached, the logs own the terminal until Ctrl-C: there is no step
		// to spin over, and nothing to wait for afterwards.
		if err := t.RunSteps(ctx, steps, ui.StepOptions{Verbose: verbose, Raw: raw}); err != nil {
			return nil, err
		}
		return nil, wrap(plan.upErr, runner.Up(ctx, plan.recreate, false))
	}
	title := "Start the containers"
	if plan.recreate {
		title = "Recreate the containers"
	}
	steps = append(steps, ui.Step{Title: title, Run: func(ctx context.Context, w io.Writer) error {
		defer withOutput(runner, w)()
		return wrap(plan.upErr, runner.Up(ctx, plan.recreate, true))
	}})

	var unready []docker.PS
	if t.Rich {
		steps = append(steps, ui.Step{Title: "Wait for the services to be healthy", Run: func(ctx context.Context, w io.Writer) error {
			var err error
			unready, err = waitHealthy(ctx, runner, w, healthTimeout)
			return err
		}})
	}
	if err := t.RunSteps(ctx, steps, ui.StepOptions{Verbose: verbose, Raw: raw}); err != nil {
		return nil, err
	}
	return unready, nil
}

// withOutput points a Compose runner's streamed output at w and returns the
// undo. A stub runner has no output to point.
func withOutput(r docker.Runner, w io.Writer) func() {
	s, ok := r.(interface{ SetOutput(io.Writer) })
	if !ok {
		return func() {}
	}
	s.SetOutput(w)
	return func() { s.SetOutput(nil) }
}

// waitHealthy polls the containers until every one has settled or the
// timeout passes, writing a progress line each round. It returns the ones
// still unsettled. Ctrl-C ends the wait early without an error: the stack is
// up either way.
func waitHealthy(ctx context.Context, runner docker.Runner, w io.Writer, timeout time.Duration) ([]docker.PS, error) {
	// The deadline bounds each ps too: a daemon that stops answering must not
	// hold the wait past it.
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	var pending []docker.PS
	for {
		rows, err := runner.PS(ctx)
		if err != nil {
			if ctx.Err() != nil {
				return pending, nil
			}
			return nil, fmt.Errorf("docker compose ps: %w", err)
		}
		pending = unsettled(rows)
		if len(pending) == 0 {
			fmt.Fprintf(w, "all %d containers ready\n", len(rows))
			return nil, nil
		}
		names := make([]string, 0, len(pending))
		for _, r := range pending {
			names = append(names, r.Service+" ("+stateWord(r)+")")
		}
		fmt.Fprintf(w, "%d/%d ready, waiting for %s\n", len(rows)-len(pending), len(rows), strings.Join(names, ", "))
		select {
		case <-ctx.Done():
			return pending, nil
		case <-time.After(healthPoll):
		}
	}
}

// unsettled are the containers not done starting. A running container is
// settled once its healthcheck passes, or at once without one; an exited one
// only when it exited 0, a one-shot job such as the bucket initialiser.
func unsettled(rows []docker.PS) []docker.PS {
	var out []docker.PS
	for _, r := range rows {
		switch {
		case r.State == "running" && (r.Health == "" || r.Health == "healthy"):
		case r.State == "exited" && strings.HasPrefix(r.Status, "Exited (0)"):
		default:
			out = append(out, r)
		}
	}
	slices.SortFunc(out, func(a, b docker.PS) int { return strings.Compare(a.Service, b.Service) })
	return out
}

func stateWord(r docker.PS) string {
	if r.State == "running" && r.Health != "" {
		return r.Health
	}
	return r.State
}

// renderStarted is what a detached start ends with: where to open the stack,
// and any container still not settled with the command that shows why.
func renderStarted(t *ui.Term, s *state.State, unready []docker.PS) string {
	if !t.Rich {
		return stackURLs(s)
	}
	th := t.Theme
	pairs := [][2]string{{"app", th.Code.Render("http://localhost/")}}
	if s.Storage.ConsoleEnabled {
		pairs = append(pairs, [2]string{"RustFS console", th.Code.Render("http://localhost:9001/rustfs/console/")})
	}
	pairs = append(pairs, [2]string{"Langfuse", th.Code.Render("http://localhost/langfuse")})
	title := th.OK.Render(ui.SymOK) + " " + th.Heading.Render("Kumoss is up")
	if len(unready) > 0 {
		title = th.Warn.Render(ui.SymWarn) + " " + th.Heading.Render("Kumoss is up, some services are still starting")
	}
	var b strings.Builder
	b.WriteString(th.Box.Render(title+"\n\n"+strings.TrimRight(t.KV(pairs), "\n")) + "\n")
	for _, r := range unready {
		b.WriteString(t.Note("warn", r.Service, stateWord(r)+", "+r.Status))
	}
	if len(unready) > 0 {
		b.WriteString(t.Hint("", "see why with", "kumoss logs -f "+unready[0].Service))
	}
	b.WriteString(t.Hint("", "open the dashboard with", "kumoss"))
	return b.String()
}
