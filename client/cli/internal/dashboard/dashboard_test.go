// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package dashboard

import (
	"bytes"
	"context"
	"fmt"
	"github.com/charmbracelet/x/ansi"
	"io"
	"os/exec"
	"strings"
	"sync"
	"testing"
	"time"

	tea "charm.land/bubbletea/v2"
	"github.com/charmbracelet/x/exp/golden"
	"github.com/charmbracelet/x/exp/teatest/v2"

	"github.com/InditexTech/kumoss/client/cli/internal/pipeline"
)

// fakeBackend serves a fixed stack and records what it was asked to do.
type fakeBackend struct {
	mu       sync.Mutex
	report   *pipeline.StatusReport
	statuses int
	actions  []string
	logLines []string
	served   int

	notInstalled bool
}

func newFake() *fakeBackend {
	return &fakeBackend{
		report: &pipeline.StatusReport{
			Version: "1.2.3", Stack: "v1.2.3",
			Services: []pipeline.ServiceStatus{
				{Service: "core", State: "running", Health: "healthy", Uptime: "Up 3 minutes"},
				{Service: "iac", State: "running", Uptime: "Up 3 minutes"},
				{Service: "langfuse-web", State: "running", Health: "starting", Uptime: "Up 20 seconds", Restarts: 2},
			},
			Probes:          []pipeline.ProbeResult{{Service: "core", URL: "http://core:8000/api/v1/auth/config", OK: true}},
			PendingRecreate: []string{"config/config.yaml changed after core was created"},
			Skipped:         []string{"notifications disabled"},
		},
		logLines: []string{"core-1  | hello from core", "iac-1  | POST /runs 201", "core-1  | GET /health 200"},
	}
}

func (f *fakeBackend) Status(context.Context) (*pipeline.StatusReport, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.statuses++
	return f.report, nil
}

func (f *fakeBackend) Doctor(context.Context) (*pipeline.DoctorReport, error) {
	return &pipeline.DoctorReport{Checks: []pipeline.Check{{Label: "docker", OK: true, Detail: "28.1.1"}}, Installed: true, Problems: []pipeline.Problem{}}, nil
}

func (f *fakeBackend) Do(_ context.Context, a Action, w io.Writer, services ...string) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.actions = append(f.actions, strings.TrimSpace(string(a)+" "+strings.Join(services, " ")))
	fmt.Fprintln(w, "done")
	return nil
}

func (f *fakeBackend) Logs(ctx context.Context, w io.Writer, _ string) error {
	for _, l := range f.logLines {
		fmt.Fprintln(w, l)
	}
	f.mu.Lock()
	f.served++
	f.mu.Unlock()
	<-ctx.Done()
	return nil
}

func (f *fakeBackend) Sections() []pipeline.Section {
	return []pipeline.Section{{Name: "llm", Services: []string{"core"}}, {Name: "cloud", Services: []string{"iac"}}}
}

func (f *fakeBackend) Command(args ...string) *exec.Cmd { return exec.Command("true", args...) }
func (f *fakeBackend) Home() string                     { return "/home/me/.kumoss" }
func (f *fakeBackend) Installed() bool                  { return !f.notInstalled }

func (f *fakeBackend) did() []string {
	f.mu.Lock()
	defer f.mu.Unlock()
	return append([]string(nil), f.actions...)
}

// The status tab as a whole, pinned: run with -update to accept a change.
func TestStatusTabGolden(t *testing.T) {
	t.Setenv("KUMOSS_TAG", "") // the header shows the tag
	m := New(t.Context(), newFake(), true)
	m.now = func() time.Time { return time.Date(2026, 12, 28, 9, 30, 0, 0, time.UTC) }
	m.Update(tea.WindowSizeMsg{Width: 100, Height: 30})
	r, _ := newFake().Status(t.Context())
	m.Update(statusMsg{report: r, installed: true})
	golden.RequireEqual(t, m.View().Content)
}

// start runs the dashboard under teatest and waits for the first status, so
// the keys typed next act on a loaded table.
func start(t *testing.T, f *fakeBackend) *teatest.TestModel {
	t.Helper()
	tm := teatest.NewTestModel(t, New(t.Context(), f, true), teatest.WithInitialTermSize(100, 30))
	teatest.WaitFor(t, tm.Output(), func([]byte) bool {
		f.mu.Lock()
		defer f.mu.Unlock()
		return f.statuses > 0
	}, teatest.WithDuration(3*time.Second))
	time.Sleep(50 * time.Millisecond) // let the status message reach the model
	return tm
}

func waitAction(t *testing.T, tm *teatest.TestModel, f *fakeBackend, want string) {
	t.Helper()
	teatest.WaitFor(t, tm.Output(), func([]byte) bool {
		for _, a := range f.did() {
			if a == want {
				return true
			}
		}
		return false
	}, teatest.WithDuration(3*time.Second))
}

// Restart is harmless and runs at once on the selected service.
func TestRestartRunsOnTheSelectedService(t *testing.T) {
	f := newFake()
	tm := start(t, f)
	tm.Type("j") // iac
	tm.Type("r")
	waitAction(t, tm, f, "restart iac")
	_ = tm.Quit()
	tm.WaitFinished(t, teatest.WithFinalTimeout(3*time.Second))
}

// Stop asks first; no leaves the service alone, yes stops it.
func TestStopAsksFirst(t *testing.T) {
	f := newFake()
	tm := start(t, f)
	tm.Type("x")
	tm.Type("n")
	time.Sleep(100 * time.Millisecond)
	if got := f.did(); len(got) != 0 {
		t.Fatalf("answering no still ran %v", got)
	}
	tm.Type("x")
	tm.Type("y")
	waitAction(t, tm, f, "stop core")
	_ = tm.Quit()
	tm.WaitFinished(t, teatest.WithFinalTimeout(3*time.Second))
}

// Bringing the whole stack down asks first too.
func TestStackDownAsksFirst(t *testing.T) {
	f := newFake()
	tm := start(t, f)
	tm.Type("D")
	tm.Type("y")
	waitAction(t, tm, f, "down")
	_ = tm.Quit()
	tm.WaitFinished(t, teatest.WithFinalTimeout(3*time.Second))
}

// The logs tab streams, parses the service prefix, and filters.
func TestLogsStreamAndFilter(t *testing.T) {
	f := newFake()
	tm := start(t, f)
	tm.Type("2")
	teatest.WaitFor(t, tm.Output(), func([]byte) bool {
		f.mu.Lock()
		defer f.mu.Unlock()
		return f.served > 0
	}, teatest.WithDuration(3*time.Second))
	time.Sleep(100 * time.Millisecond)
	tm.Type("/")
	tm.Type("post")
	tm.Send(tea.KeyPressMsg{Code: tea.KeyEnter})
	_ = tm.Quit()
	m := tm.FinalModel(t, teatest.WithFinalTimeout(3*time.Second)).(*Model)

	if m.tab != tabLogs || len(m.logs.lines) != 3 {
		t.Fatalf("tab=%v lines=%+v", m.tab, m.logs.lines)
	}
	if m.logs.lines[0].service != "core-1" || m.logs.lines[0].text != "hello from core" {
		t.Errorf("prefix not parsed: %+v", m.logs.lines[0])
	}
	view := m.logs.vp.View()
	if m.logs.filter != "post" || !strings.Contains(view, "/runs") || strings.Contains(view, "hello") {
		t.Errorf("filter %q left:\n%s", m.logs.filter, view)
	}
}

func TestParseLogLine(t *testing.T) {
	if l := parseLogLine("core-1  | a | b"); l.service != "core-1" || l.text != "a | b" {
		t.Errorf("%+v", l)
	}
	if l := parseLogLine("no prefix"); l.service != "" || l.text != "no prefix" {
		t.Errorf("%+v", l)
	}
}

// A service keeps its colour whatever its replica number.
func TestServiceColourIgnoresTheReplica(t *testing.T) {
	if serviceColor("core-1") != serviceColor("core-2") {
		t.Error("replicas of one service got different colours")
	}
}

func TestOverlayKeepsThePageAroundTheBox(t *testing.T) {
	page := strings.Repeat("..........\n", 4) + ".........."
	got := overlay(page, "XX\nXX", 10, 5)
	want := "..........\n....XX....\n....XX....\n..........\n.........."
	if got != want {
		var b bytes.Buffer
		fmt.Fprintf(&b, "got:\n%s\nwant:\n%s", got, want)
		t.Error(b.String())
	}
}

// A home init never finished points at the wizard, and stack up is refused
// instead of handing compose a stack with no .env files.
func TestNotInstalledPointsAtTheWizard(t *testing.T) {
	f := newFake()
	f.notInstalled = true
	f.report = &pipeline.StatusReport{}
	tm := start(t, f)
	tm.Type("u")
	time.Sleep(100 * time.Millisecond)
	_ = tm.Quit()
	m, ok := tm.FinalModel(t, teatest.WithFinalTimeout(3*time.Second)).(*Model)
	if !ok {
		t.Fatal("final model is not a *Model")
	}
	if got := f.did(); len(got) != 0 {
		t.Fatalf("stack up ran on an uninstalled home: %v", got)
	}
	if view := m.viewStatus(); !strings.Contains(view, "not installed in /home/me/.kumoss") {
		t.Errorf("status tab does not say the home is not installed:\n%s", view)
	}
	if !strings.Contains(m.toast, "press i") {
		t.Errorf("stack up toast = %q, want the wizard hint", m.toast)
	}
}

// The filter highlight works on runes: lowering "Ⱥ" changes its byte length,
// which used to slice the line mid-rune and panic.
func TestHighlightSurvivesLengthChangingCase(t *testing.T) {
	got := ansi.Strip(highlight("x Ⱥb y", "ⱥB"))
	if got != "x Ⱥb y" {
		t.Errorf("highlight changed the text: %q", got)
	}
	if !strings.Contains(highlight("x Ⱥb y", "ⱥB"), "\x1b[") {
		t.Error("the match was not marked")
	}
}

// More services than rows: the table shows the window holding the cursor.
func TestStatusTableKeepsTheSelectionVisible(t *testing.T) {
	m := New(t.Context(), newFake(), true)
	m.Update(tea.WindowSizeMsg{Width: 100, Height: 30})
	r := &pipeline.StatusReport{}
	for i := range 20 {
		r.Services = append(r.Services, pipeline.ServiceStatus{Service: fmt.Sprintf("svc-%02d", i), State: "running"})
	}
	m.Update(statusMsg{report: r, installed: true})
	m.View() // sizes the body
	m.selected = 19
	table := ansi.Strip(m.servicesTable())
	if !strings.Contains(table, "svc-19") || strings.Contains(table, "svc-00") {
		t.Errorf("window does not follow the cursor:\n%s", table)
	}
	if !strings.Contains(table, "of 20") {
		t.Errorf("no row range shown:\n%s", table)
	}
}
