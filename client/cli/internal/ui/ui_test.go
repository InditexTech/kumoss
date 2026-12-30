// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package ui

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"strings"
	"testing"

	"charm.land/lipgloss/v2"
	"github.com/charmbracelet/colorprofile"
	"github.com/charmbracelet/x/exp/golden"
)

// rich is a styled Term over a buffer, with a fixed size and palette, so the
// golden files do not depend on the machine running the tests.
func rich(w io.Writer) *Term {
	return NewWith(w, Options{Rich: true, Dark: true, Width: 80, Profile: colorprofile.TrueColor})
}

// A buffer is not a terminal: New must pick the plain layout for it, or
// every piped command would print borders and escape codes.
func TestNewTreatsABufferAsPlain(t *testing.T) {
	tm := New(&bytes.Buffer{}, strings.NewReader(""))
	if tm.Rich || tm.Interactive {
		t.Errorf("a buffer was taken for a terminal: rich=%v interactive=%v", tm.Rich, tm.Interactive)
	}
}

// Plain output is what scripts read, so it keeps the CLI's old text exactly.
func TestPlainRenderersKeepTheOldText(t *testing.T) {
	p := Plain(io.Discard)
	cases := []struct{ name, got, want string }{
		{"banner", p.Banner("1.2.3", "v1.2.3"), "Kumoss 1.2.3 (stack v1.2.3)\n"},
		{"check ok", p.Check(true, "home", "/x"), "ok   home             /x\n"},
		{"check fail", p.Check(false, "docker", "not found"), "FAIL docker           not found\n"},
		{"note", p.Note("skip", "skipped", "notifications disabled"), "skipped: notifications disabled\n"},
		{"note bare", p.Note("info", "", "Aborted."), "Aborted.\n"},
		{"hint", p.Hint("fix with: kumoss config llm", "fix with", "kumoss config llm"), "fix with: kumoss config llm\n"},
		{"diff", p.Diff("a:\n+ X=1\n"), "a:\n+ X=1\n"},
		{"markdown", p.Markdown("# Title\n"), "# Title\n"},
		{"table", p.Table([]string{"Service", "State"}, [][]string{{"core", "running"}}, nil), "SERVICE  STATE\ncore     running\n"},
		{"files", p.FileTree("/h", []File{{Rel: "kumoss.yaml"}, {Rel: "src/core/.env", Note: "0600"}}), "  /h/kumoss.yaml\n  /h/src/core/.env (0600)\n"},
	}
	for _, c := range cases {
		if c.got != c.want {
			t.Errorf("%s:\n got %q\nwant %q", c.name, c.got, c.want)
		}
	}
}

// The styled layout as a whole, pinned so a palette or layout change is a
// reviewed diff. Run with -update to accept one.
func TestRichRenderersGolden(t *testing.T) {
	tm := rich(io.Discard)
	var b strings.Builder
	b.WriteString(tm.Banner("1.2.3", "v1.2.3"))
	b.WriteString(tm.Heading("Services"))
	b.WriteString(tm.Table([]string{"Service", "State"}, [][]string{{"core", "running"}, {"iac", "exited"}},
		func(_, col int, cell string) lipgloss.Style {
			if col == 1 {
				return tm.Theme.State(cell)
			}
			return tm.Theme.Code
		}))
	b.WriteString(tm.Check(true, "docker", "28.1.1"))
	b.WriteString(tm.Check(false, "generated files", "ANTHROPIC_API_KEY is empty"))
	b.WriteString(tm.Note("warn", "pending recreate", "config.yaml changed"))
	b.WriteString(tm.Hint("", "fix with", "kumoss config llm"))
	b.WriteString(tm.Diff("core/.env:\n- A=1\n+ A=2\nkumoss.yaml: unchanged\n\nRecreate: [core]\n"))
	b.WriteString(tm.FileTree("~/.kumoss", []File{{Rel: "kumoss.yaml"}, {Rel: "src/core/.env", Note: "0600"}}))
	golden.RequireEqual(t, b.String())
}

// Plain mode streams the raw output as it comes and prints no titles, the
// way the CLI always ran compose.
func TestRunStepsPlainStreamsTheRawOutput(t *testing.T) {
	var out, raw bytes.Buffer
	err := Plain(&out).RunSteps(t.Context(), []Step{
		{Title: "Pull", Run: func(_ context.Context, w io.Writer) error { _, err := io.WriteString(w, "pulled\n"); return err }},
	}, StepOptions{Raw: &raw})
	if err != nil {
		t.Fatal(err)
	}
	if raw.String() != "pulled\n" || out.Len() != 0 {
		t.Errorf("raw=%q out=%q", raw.String(), out.String())
	}
}

// A spinner hides the output; a failure must bring its end back, or the
// reason compose gave is lost. Later steps do not run.
func TestRunStepsShowsTheTailOfAFailedStep(t *testing.T) {
	var out bytes.Buffer
	ran := false
	err := rich(&out).RunSteps(t.Context(), []Step{
		{Title: "Pull the images", Run: func(_ context.Context, w io.Writer) error {
			for i := range 30 {
				fmt.Fprintf(w, "line %d\n", i)
			}
			return errors.New("pull failed")
		}},
		{Title: "Start", Run: func(context.Context, io.Writer) error { ran = true; return nil }},
	}, StepOptions{})
	if err == nil || err.Error() != "pull failed" {
		t.Fatalf("err = %v, want the step's", err)
	}
	if ran {
		t.Error("a step ran after a failure")
	}
	got := out.String()
	for _, want := range []string{"last output", "line 29", "line 10"} {
		if !strings.Contains(got, want) {
			t.Errorf("output lacks %q:\n%s", want, got)
		}
	}
	if strings.Contains(got, "line 9\n") {
		t.Errorf("tail is longer than %d lines:\n%s", tailLines, got)
	}
}

// Verbose shows every step's output even on a terminal.
func TestRunStepsVerboseStreams(t *testing.T) {
	var out, raw bytes.Buffer
	err := rich(&out).RunSteps(t.Context(), []Step{
		{Title: "Up", Run: func(_ context.Context, w io.Writer) error { _, err := io.WriteString(w, "started\n"); return err }},
	}, StepOptions{Verbose: true, Raw: &raw})
	if err != nil {
		t.Fatal(err)
	}
	if raw.String() != "started\n" || !strings.Contains(out.String(), "Up") {
		t.Errorf("raw=%q out=%q", raw.String(), out.String())
	}
}

// Off a terminal only y or yes confirms; EOF is a no.
func TestConfirmReadsALineOffATerminal(t *testing.T) {
	for in, want := range map[string]bool{"y\n": true, "YES\n": true, "n\n": false, "": false, "maybe\n": false} {
		got, err := Plain(io.Discard).Confirm(strings.NewReader(in), "Delete?", "", "Yes", "No")
		if err != nil || got != want {
			t.Errorf("Confirm(%q) = %v, %v; want %v", in, got, err, want)
		}
	}
}

// Compose redraws progress with carriage returns: each is a line too, and
// escape codes never reach the log.
func TestLineWriterSplitsOnCROrLF(t *testing.T) {
	log := &lineLog{}
	var seen []string
	w := &lineWriter{log: log, emit: func(s string) { seen = append(seen, s) }}
	_, _ = io.WriteString(w, "a\rb\n\x1b[32mc\x1b[0m")
	w.flush()
	if strings.Join(seen, ",") != "a,b,c" || log.tail(2) != "b\nc" {
		t.Errorf("seen=%v tail=%q", seen, log.tail(2))
	}
}
