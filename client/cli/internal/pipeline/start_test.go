// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package pipeline

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/InditexTech/kumoss/client/cli/internal/docker"
	"github.com/InditexTech/kumoss/client/cli/internal/home"
	"github.com/InditexTech/kumoss/client/cli/internal/state"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
	"github.com/charmbracelet/colorprofile"
)

// A container is settled once it runs and passes its check, or runs with no
// check at all; a one-shot job is settled when it exited 0, and not when it
// failed.
func TestUnsettledFollowsHealthAndExitCodes(t *testing.T) {
	rows := []docker.PS{
		{Service: "proxy", State: "running"},
		{Service: "core", State: "running", Health: "healthy"},
		{Service: "langfuse-web", State: "running", Health: "starting"},
		{Service: "langfuse-bucket", State: "exited", Status: "Exited (0) 2 minutes ago"},
		{Service: "iac", State: "exited", Status: "Exited (1) 2 minutes ago"},
		{Service: "redis", State: "restarting"},
	}
	var got []string
	for _, r := range unsettled(rows) {
		got = append(got, r.Service)
	}
	if want := "iac,langfuse-web,redis"; strings.Join(got, ",") != want {
		t.Errorf("unsettled = %v, want %s", got, want)
	}
}

// psSequence answers ps with each row set in turn, then the last one again.
type psSequence struct {
	recordingDocker
	seq   [][]docker.PS
	calls int
}

func (p *psSequence) PS(context.Context) ([]docker.PS, error) {
	rows := p.seq[min(p.calls, len(p.seq)-1)]
	p.calls++
	return rows, nil
}

func TestWaitHealthyReturnsOnceEverythingSettles(t *testing.T) {
	defer func(d time.Duration) { healthPoll = d }(healthPoll)
	healthPoll = time.Millisecond
	runner := &psSequence{seq: [][]docker.PS{
		{{Service: "core", State: "running", Health: "starting"}},
		{{Service: "core", State: "running", Health: "healthy"}},
	}}
	var progress bytes.Buffer
	unready, err := waitHealthy(t.Context(), runner, &progress, time.Minute)
	if err != nil || len(unready) != 0 {
		t.Fatalf("unready=%v err=%v", unready, err)
	}
	if !strings.Contains(progress.String(), "waiting for core (starting)") {
		t.Errorf("no progress line naming core:\n%s", progress.String())
	}
}

// Past the timeout the stack is up anyway: the slow ones are reported, not
// an error.
func TestWaitHealthyReportsWhatDidNotSettleInTime(t *testing.T) {
	defer func(d time.Duration) { healthPoll = d }(healthPoll)
	healthPoll = time.Millisecond
	runner := &psSequence{seq: [][]docker.PS{{{Service: "langfuse-web", State: "running", Health: "starting"}}}}
	unready, err := waitHealthy(t.Context(), runner, io.Discard, 5*time.Millisecond)
	if err != nil || len(unready) != 1 || unready[0].Service != "langfuse-web" {
		t.Fatalf("unready=%v err=%v", unready, err)
	}
}

// The styled summary keeps the addresses and names what is still starting,
// with the command that shows why.
func TestRenderStartedNamesTheSlowServices(t *testing.T) {
	tm := ui.NewWith(io.Discard, ui.Options{Rich: true, Dark: true, Profile: colorprofile.ASCII})
	got := renderStarted(tm, &state.State{}, []docker.PS{{Service: "langfuse-web", State: "running", Health: "starting"}})
	for _, want := range []string{"Kumoss is up", "http://localhost/", "langfuse-web", "kumoss logs -f langfuse-web"} {
		if !strings.Contains(got, want) {
			t.Errorf("summary lacks %q:\n%s", want, got)
		}
	}
	if plain := renderStarted(ui.Plain(io.Discard), &state.State{}, nil); plain != stackURLs(&state.State{}) {
		t.Errorf("plain summary changed:\n%s", plain)
	}
}

// Only the files this run wrote are listed, and the owner-only ones say so.
func TestWrittenSinceListsTheNewFilesOnly(t *testing.T) {
	h := home.Home{Root: t.TempDir()}
	old := h.ConfigYAML()
	if err := os.MkdirAll(filepath.Dir(old), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(old, nil, 0o644); err != nil {
		t.Fatal(err)
	}
	past := time.Now().Add(-time.Hour)
	if err := os.Chtimes(old, past, past); err != nil {
		t.Fatal(err)
	}
	start := time.Now()
	if err := os.WriteFile(h.StateFile(), nil, 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(h.CoreDir(), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(h.CoreEnv(), nil, 0o600); err != nil {
		t.Fatal(err)
	}

	got := writtenSince(h, start)
	if len(got) != 2 || got[0].Rel != "kumoss.yaml" || got[1].Rel != "src/core/.env" || got[1].Note != "0600" {
		t.Errorf("written = %+v", got)
	}
}

// --json is for scripts: one object, the same facts as the text.
func TestStatusReportJSON(t *testing.T) {
	r := &StatusReport{
		Version: "1.2.3", Stack: "v1.2.3",
		Services:        []ServiceStatus{{Service: "core", State: "running", Health: "healthy", Uptime: "Up 3 minutes"}},
		Probes:          []ProbeResult{{Service: "core", URL: coreConfigURL, OK: true}},
		PendingRecreate: []string{}, Skipped: []string{"notifications disabled"},
	}
	var b bytes.Buffer
	if err := writeJSON(&b, r); err != nil {
		t.Fatal(err)
	}
	var back map[string]any
	if err := json.Unmarshal(b.Bytes(), &back); err != nil {
		t.Fatalf("not JSON: %v\n%s", err, b.String())
	}
	for _, key := range []string{"version", "stack", "services", "probes", "pending_recreate", "skipped"} {
		if _, ok := back[key]; !ok {
			t.Errorf("JSON lacks %q:\n%s", key, b.String())
		}
	}
}

// doctor --json carries every check and keeps the exit status.
func TestDoctorJSONKeepsTheExitStatus(t *testing.T) {
	var b bytes.Buffer
	lookPath, output := fakeTooling([]string{"docker"}, nil)
	err := RunDoctor(t.Context(), DoctorOptions{
		Home: doctorHome(t), LookPath: lookPath, Output: output, Out: &b, JSON: true,
	})
	if err == nil {
		t.Error("doctor --json passed with no docker installed")
	}
	var r DoctorReport
	if err := json.Unmarshal(b.Bytes(), &r); err != nil {
		t.Fatalf("not JSON: %v\n%s", err, b.String())
	}
	if len(r.Checks) != 4 || r.Checks[0].OK || r.Failed == 0 || r.Installed {
		t.Errorf("report = %+v", r)
	}
	if r.InitCommand != "kumoss init" && !strings.Contains(r.InitCommand, "KUMOSS_HOME=") {
		t.Errorf("init command = %q", r.InitCommand)
	}
}

// Startable is run's check as one line: no install sends you to init, and a
// broken file names the first problem with its fix.
func TestStartableNamesTheFirstProblem(t *testing.T) {
	h := home.Home{Root: t.TempDir()}
	err := Startable(h)
	if err == nil || !strings.Contains(err.Error(), "run kumoss init first") {
		t.Fatalf("no install: got %v", err)
	}
}

// A kumoss.yaml that does not parse is a failed check, printed with the
// machine checks instead of hiding them.
func TestDoctorKeepsTheMachineChecksWhenTheStateIsBroken(t *testing.T) {
	h := doctorHome(t)
	if err := os.MkdirAll(h.Root, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(h.StateFile(), []byte("llm: [unclosed"), 0o600); err != nil {
		t.Fatal(err)
	}
	lookPath, output := fakeTooling([]string{"docker"}, nil)
	r, err := CollectDoctor(t.Context(), DoctorOptions{Home: h, LookPath: lookPath, Output: output})
	if err != nil {
		t.Fatalf("doctor stopped: %v", err)
	}
	if len(r.Checks) != 4 || len(r.Problems) != 1 || !strings.Contains(r.Problems[0].Message, "cannot be read") {
		t.Errorf("report = %+v", r)
	}
}
