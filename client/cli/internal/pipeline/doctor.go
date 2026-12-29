// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package pipeline

import (
	"context"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"

	"github.com/InditexTech/kumoss/client/cli/internal/buildinfo"
	"github.com/InditexTech/kumoss/client/cli/internal/home"
	"github.com/InditexTech/kumoss/client/cli/internal/state"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
)

// DoctorOptions is the resolved input to RunDoctor.
type DoctorOptions struct {
	// Home is the root every check reads from, resolved from --home. Doctor
	// never writes under it.
	Home home.Home
	// Source says how Home was chosen, so a missing home can name the flag
	// the user needs: --home for anything but the default.
	Source home.Source
	// LookPath and Output are the seams tests stub, so the checks run without
	// docker. nil runs the real binary.
	LookPath func(string) (string, error)
	Output   func(ctx context.Context, name string, args ...string) (string, error)
	Out      io.Writer
	// JSON prints the report as one JSON object instead of the text layout.
	JSON bool
}

// Check is one line of the doctor report.
type Check struct {
	Label  string `json:"label"`  // what was checked, e.g. "docker compose"
	OK     bool   `json:"ok"`     // false marks the line FAIL
	Detail string `json:"detail"` // the version, the path, or why it failed
}

// DoctorReport is every check doctor made, collected before any of it is
// printed so the text and the JSON say the same thing.
type DoctorReport struct {
	Version string  `json:"version"`
	Stack   string  `json:"stack"`
	Checks  []Check `json:"checks"`
	// Installed is false for a home that never ran init. That is a pass: the
	// files are only checked once there are files.
	Installed bool   `json:"installed"`
	InitHint  string `json:"init_hint,omitempty"`
	// InitCommand is the command alone, for the styled hint.
	InitCommand string `json:"init_command,omitempty"`
	StateFile   string `json:"state_file"`
	// Problems are the generated files that disagree with kumoss.yaml, each
	// with the command that rewrites them.
	Problems []Problem `json:"problems"`
	Failed   int       `json:"failed"`
}

// RunDoctor checks what the stack needs from the machine, then the generated
// files. Every check is printed, so one failure never hides the rest; the
// returned error counts the failed ones and drives the exit status. A home that
// never ran init is a pass, not a failure: it only points at kumoss init.
func RunDoctor(ctx context.Context, opts DoctorOptions) error {
	out := opts.Out
	if out == nil {
		out = io.Discard
	}
	t := ui.New(out, nil)
	if opts.JSON {
		// JSON is for a program: no spinner frames ahead of the object.
		t = ui.Plain(out)
	}
	var report *DoctorReport
	err := t.Spin(ctx, "Checking docker and the generated files…", func(ctx context.Context) error {
		var err error
		report, err = CollectDoctor(ctx, opts)
		return err
	})
	if err != nil {
		return err
	}
	if opts.JSON {
		if err := writeJSON(out, report); err != nil {
			return err
		}
	} else {
		t.Print(RenderDoctor(t, report))
	}
	if report.Failed == 0 {
		return nil
	}
	return fmt.Errorf("%s failed", plural(report.Failed, "check", "checks"))
}

// CollectDoctor runs every check without printing any of them.
func CollectDoctor(ctx context.Context, opts DoctorOptions) (*DoctorReport, error) {
	lookPath := opts.LookPath
	if lookPath == nil {
		lookPath = exec.LookPath
	}
	output := opts.Output
	if output == nil {
		output = runOutput
	}
	r := &DoctorReport{
		Version: buildinfo.Version,
		Stack:   buildinfo.KumossTag(),
		Checks: []Check{
			checkBinary("docker", lookPath, output),
			checkCompose(ctx, lookPath, output),
			checkDaemon(ctx, output),
			checkHome(opts.Home),
		},
		StateFile: opts.Home.StateFile(),
		Problems:  []Problem{},
	}
	for _, c := range r.Checks {
		if !c.OK {
			r.Failed++
		}
	}

	// The files are checked only once a home exists: an install that never ran
	// init is the expected state of a fresh machine, not a failure. Doctor still
	// reports the machine checks above, which is what a fresh machine needs.
	exists, err := state.StateFileExist(opts.Home.StateFile())
	if err != nil {
		return nil, err
	}
	if !exists {
		r.InitHint = initHint(opts.Home, opts.Source)
		r.InitCommand = initCommand(opts.Home, opts.Source)
		return r, nil
	}
	r.Installed = true
	s, err := state.Load(opts.Home.StateFile())
	if err != nil {
		// A broken kumoss.yaml is one more failed check, not a reason to hide
		// the machine checks already made.
		r.Problems = append(r.Problems, Problem{
			Message: fmt.Sprintf("%s cannot be read: %v", opts.Home.StateFile(), err),
			Fix:     "kumoss init",
		})
		r.Failed++
		return r, nil
	}
	r.Problems = append(r.Problems, Preflight(opts.Home, s)...)
	if len(r.Problems) > 0 {
		// Every drifted file is one failed check: they share the fix list.
		r.Failed++
	}
	return r, nil
}

// RenderDoctor lays the report out for t. A terminal gets the checks grouped,
// with the fixes as rendered Markdown; anything else the "ok"/"FAIL" column
// the CLI always printed.
func RenderDoctor(t *ui.Term, r *DoctorReport) string {
	return t.Banner(r.Version, r.Stack) + "\n" + RenderDoctorChecks(t, r)
}

// RenderDoctorChecks is the report without the banner, for a view that
// already shows the version.
func RenderDoctorChecks(t *ui.Term, r *DoctorReport) string {
	var b strings.Builder
	if t.Rich {
		b.WriteString(t.Heading("Machine"))
	}
	for _, c := range r.Checks {
		b.WriteString(t.Check(c.OK, c.Label, c.Detail))
	}
	if t.Rich {
		b.WriteString("\n")
		b.WriteString(t.Heading("Install"))
	}
	if !r.Installed {
		if t.Rich {
			b.WriteString(t.Note("info", "", "No "+r.StateFile+" yet."))
			b.WriteString(t.Hint("", "install it with", r.InitCommand))
			return b.String()
		}
		fmt.Fprintf(&b, "\nNo %s yet. %s\n", r.StateFile, r.InitHint)
		return b.String()
	}
	if len(r.Problems) == 0 {
		b.WriteString(t.Check(true, "generated files", "agree with kumoss.yaml"))
		return b.String()
	}
	for _, p := range r.Problems {
		detail := p.Message + " (" + p.Fix + ")"
		if t.Rich {
			detail = p.Message
		}
		b.WriteString(t.Check(false, "generated files", detail))
	}
	if t.Rich {
		b.WriteString(t.Markdown(fixesMarkdown(r.Problems)))
	}
	return b.String()
}

// fixesMarkdown lists each distinct fix once, with the problems it resolves.
func fixesMarkdown(problems []Problem) string {
	var b strings.Builder
	b.WriteString("### How to fix\n\n")
	for _, fix := range fixes(problems) {
		n := 0
		for _, p := range problems {
			if p.Fix == fix {
				n++
			}
		}
		fmt.Fprintf(&b, "- `%s` rewrites %s\n", fix, plural(n, "problem", "problems"))
	}
	return b.String()
}

// initHint is the command that creates the missing home. The default root needs
// no flag. --home is hidden, so the hint names KUMOSS_HOME instead: it is the
// supported way to pick another home, and it still works with the flag hidden.
func initHint(h home.Home, src home.Source) string {
	if src == home.SourceDefault {
		return "Run " + initCommand(h, src) + "."
	}
	return "Run " + initCommand(h, src) + " to install into this home."
}

// initCommand is initHint's command alone, for the styled hint.
func initCommand(h home.Home, src home.Source) string {
	if src == home.SourceDefault {
		return "kumoss init"
	}
	return "KUMOSS_HOME=" + h.Root + " kumoss init"
}

// checkBinary reports whether name is on PATH, with its version when the binary
// answers. Only a failed lookup counts as missing: a binary that cannot print a
// version is still installed.
func checkBinary(name string, lookPath func(string) (string, error), output func(context.Context, string, ...string) (string, error)) Check {
	path, err := lookPath(name)
	if err != nil {
		return Check{Label: name, Detail: "not found on PATH"}
	}
	version, err := output(context.Background(), name, "--version")
	if err != nil {
		return Check{Label: name, OK: true, Detail: path}
	}
	return Check{Label: name, OK: true, Detail: path + " (" + firstLine(version) + ")"}
}

// checkCompose needs compose v2 or newer: the v1 binary has neither
// `--policy missing` nor the health reporting the status table reads. Compose
// has shipped major versions beyond 2, so the check is a lower bound, not a
// match.
func checkCompose(ctx context.Context, lookPath func(string) (string, error), output func(context.Context, string, ...string) (string, error)) Check {
	if _, err := lookPath("docker"); err != nil {
		return Check{Label: "docker compose", Detail: "needs docker"}
	}
	version, err := output(ctx, "docker", "compose", "version", "--short")
	if err != nil {
		// `version --short` is v2-only, so a failure can mean either a missing
		// plugin or a v1 binary that does not know the flag.
		if _, legacyErr := output(ctx, "docker", "compose", "version"); legacyErr == nil {
			return Check{Label: "docker compose", Detail: "v1 found; v2 or newer is required"}
		}
		return Check{Label: "docker compose", Detail: "not installed; install Docker Compose v2 or newer"}
	}
	v := strings.TrimSpace(version)
	if major, ok := composeMajor(v); !ok || major < 2 {
		return Check{Label: "docker compose", Detail: v + " found; v2 or newer is required"}
	}
	return Check{Label: "docker compose", OK: true, Detail: v}
}

// composeMajor reads the leading integer of a compose version, tolerating the
// v prefix and any suffix.
func composeMajor(v string) (int, bool) {
	v = strings.TrimPrefix(v, "v")
	end := 0
	for end < len(v) && v[end] >= '0' && v[end] <= '9' {
		end++
	}
	if end == 0 {
		return 0, false
	}
	n, err := strconv.Atoi(v[:end])
	return n, err == nil
}

// checkDaemon reports whether the engine answers. The CLI, not the version, is
// what tells an installed-but-stopped Docker apart from a missing one.
func checkDaemon(ctx context.Context, output func(context.Context, string, ...string) (string, error)) Check {
	out, err := output(ctx, "docker", "info", "--format", "{{.ServerVersion}}")
	if err != nil {
		return Check{Label: "docker daemon", Detail: "not reachable; start Docker"}
	}
	return Check{Label: "docker daemon", OK: true, Detail: "server " + strings.TrimSpace(out)}
}

// checkHome needs the root writable: init writes every generated file under it.
// It writes nothing, not even a probe file: doctor reports, so a typo'd --home
// must not leave an empty directory behind. Permission bits are the closest a
// read-only check gets; the kernel still has the final say (ACLs, read-only
// mounts), which only init discovers.
func checkHome(h home.Home) Check {
	dir := h.Root
	var info os.FileInfo
	for {
		var err error
		info, err = os.Stat(dir)
		if err == nil {
			if !info.IsDir() {
				return Check{Label: "home", Detail: dir + " is not a directory"}
			}
			break
		}
		if !os.IsNotExist(err) {
			return Check{Label: "home", Detail: dir + ": " + err.Error()}
		}
		parent := filepath.Dir(dir)
		if parent == dir {
			return Check{Label: "home", Detail: dir + " has no existing parent"}
		}
		dir = parent
	}
	if info.Mode().Perm()&0o200 == 0 {
		return Check{Label: "home", Detail: dir + " is not writable"}
	}
	if dir != h.Root {
		return Check{Label: "home", OK: true, Detail: h.Root + " does not exist yet; init will create it"}
	}
	return Check{Label: "home", OK: true, Detail: h.Root}
}

// firstLine keeps a version string on the check's one line.
func firstLine(s string) string {
	s = strings.TrimSpace(s)
	if i := strings.IndexByte(s, '\n'); i > 0 {
		return s[:i]
	}
	return s
}

// runOutput runs one command and returns its combined output. Only the fixed
// command lines built by the checks reach here; arguments are passed as separate
// argv entries, so no shell ever parses them.
func runOutput(ctx context.Context, name string, args ...string) (string, error) {
	// nosemgrep: go.lang.security.audit.dangerous-exec-command.dangerous-exec-command
	out, err := exec.CommandContext(ctx, name, args...).CombinedOutput()
	return string(out), err
}
