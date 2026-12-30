// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package pipeline

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"strconv"
	"strings"
	"sync"
	"text/tabwriter"

	"charm.land/lipgloss/v2"

	"github.com/InditexTech/kumoss/client/cli/internal/buildinfo"
	"github.com/InditexTech/kumoss/client/cli/internal/docker"
	"github.com/InditexTech/kumoss/client/cli/internal/home"
	"github.com/InditexTech/kumoss/client/cli/internal/render"
	"github.com/InditexTech/kumoss/client/cli/internal/state"
	"github.com/InditexTech/kumoss/client/cli/internal/tui"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
)

// StatusOptions is the resolved input to RunStatus.
type StatusOptions struct {
	Home home.Home
	// Compose is the stack. nil builds the real runner; tests inject a stub.
	Compose *docker.Compose
	Out     io.Writer
	// JSON prints the report as one JSON object instead of the text layout.
	JSON bool
}

// StatusReport is everything status shows, collected once so the text, the
// JSON and the dashboard all read the same facts.
type StatusReport struct {
	Version  string          `json:"version"`
	Stack    string          `json:"stack"`
	Services []ServiceStatus `json:"services"`
	Probes   []ProbeResult   `json:"probes"`
	// PendingRecreate names generated files changed after their container.
	PendingRecreate []string `json:"pending_recreate"`
	// Skipped names the optional pieces the install left off or unset.
	Skipped []string `json:"skipped"`
}

// ServiceStatus is one container's row.
type ServiceStatus struct {
	Service  string `json:"service"`
	State    string `json:"state"`
	Health   string `json:"health,omitempty"`
	Uptime   string `json:"uptime"`
	Restarts int    `json:"restarts"`
}

// ProbeResult is one health endpoint asked from inside the stack.
type ProbeResult struct {
	Service string `json:"service"`
	URL     string `json:"url"`
	OK      bool   `json:"ok"`
}

// statusURLs are the probes: the core's unauthenticated auth config, which
// proves it is serving and not just up, and each sidecar's own health endpoint,
// by its compose service name. Only nginx is published on the host and it
// forwards /api to core alone, so a sidecar has no host address to probe: these
// are fetched from inside the stack.
const coreConfigURL = "http://core:8000/api/v1/auth/config"

// probeTarget is where each service answers, from its Dockerfile's EXPOSE and
// the compose file's expose. The ports differ — iac 8082, mapping 8081, the
// rest 8080 — so a single shared port made a probe read unreachable while the
// service was serving. langfuse-web is not a Kumoss sidecar and serves no
// /healthz: its path is the one its own compose healthcheck uses.
var probeTarget = map[string]struct {
	port int
	path string
}{
	"iac":           {8082, "/healthz"},
	"mapping":       {8081, "/healthz"},
	"notifications": {8080, "/healthz"},
	"langfuse-web":  {3000, "/api/public/health"},
}

// healthzURL is the probe for one service, or "" for a service with no health
// endpoint worth asking.
func healthzURL(service string) string {
	t, ok := probeTarget[service]
	if !ok {
		return ""
	}
	return fmt.Sprintf("http://%s:%d%s", service, t.port, t.path)
}

// RunStatus prints the stack's containers, its health probes, the files
// changed since their container started, and the pieces left unconfigured.
func RunStatus(ctx context.Context, opts StatusOptions) error {
	out := opts.Out
	if out == nil {
		out = io.Discard
	}
	c := opts.Compose
	if c == nil {
		c = docker.NewCompose(opts.Home)
	}
	t := ui.New(out, nil)
	if opts.JSON {
		// JSON is for a program: no spinner frames ahead of the object.
		t = ui.Plain(out)
	}

	var report *StatusReport
	err := t.Spin(ctx, "Asking docker compose and probing the services…", func(ctx context.Context) error {
		var err error
		report, err = CollectStatus(ctx, opts.Home, c)
		return err
	})
	if err != nil {
		return err
	}
	if opts.JSON {
		return writeJSON(out, report)
	}
	t.Print(RenderStatus(t, report))
	return nil
}

// CollectStatus gathers the report. No containers is not an error: the
// report just has no services, and nothing is probed. A nil c is a home with
// no compose file yet, which has no containers either.
func CollectStatus(ctx context.Context, h home.Home, c *docker.Compose) (*StatusReport, error) {
	r := &StatusReport{
		Version:         buildinfo.Version,
		Stack:           buildinfo.KumossTag(),
		Services:        []ServiceStatus{},
		Probes:          []ProbeResult{},
		PendingRecreate: []string{},
		Skipped:         []string{},
	}
	if c == nil {
		return r, nil
	}
	rows, err := c.PS(ctx)
	if err != nil {
		return nil, fmt.Errorf("docker compose ps: %w", err)
	}
	if len(rows) == 0 {
		return r, nil
	}
	r.Services = servicesOf(rows)
	r.Probes = probesOf(ctx, c.Probe, rows)
	// Best effort: a missing state file is a half-written home, not a reason to
	// fail the whole report.
	if s, err := state.Load(h.StateFile()); err == nil {
		// Shared with kumoss run, which acts on the same list instead of
		// reporting it: compose compares the service definition, not the
		// bytes of a mounted file, so those changes are not live yet.
		r.PendingRecreate = append(r.PendingRecreate, staleFiles(h, rows)...)
		r.Skipped = append(r.Skipped, skippedOf(h, s)...)
	}
	return r, nil
}

// RenderStatus lays the report out for t: a bordered table and symbols on a
// terminal, the tab-aligned text the CLI always printed anywhere else.
func RenderStatus(t *ui.Term, r *StatusReport) string {
	var b strings.Builder
	b.WriteString(t.Banner(r.Version, r.Stack))
	b.WriteString("\n")
	if len(r.Services) == 0 {
		if t.Rich {
			b.WriteString(t.Note("info", "", "No containers yet."))
			b.WriteString(t.Hint("", "start them with", "kumoss init"))
		} else {
			b.WriteString("No containers. Run kumoss init.\n")
		}
		return b.String()
	}
	b.WriteString(renderServices(t, r.Services))
	b.WriteString("\n")
	b.WriteString(renderProbes(t, r.Probes))
	if len(r.PendingRecreate) > 0 {
		b.WriteString("\n")
		for _, line := range r.PendingRecreate {
			b.WriteString(t.Note("warn", "pending recreate", line))
		}
		// A mount change alters the definition itself, so the container is
		// replaced rather than restarted.
		b.WriteString(t.Hint("run kumoss config cloud (or engine) to rewrite the mounts and recreate them",
			"rewrite the mounts and recreate them with", "kumoss config cloud"))
	}
	if len(r.Skipped) > 0 {
		b.WriteString("\n")
		for _, line := range r.Skipped {
			b.WriteString(t.Note("skip", "skipped", line))
		}
	}
	return b.String()
}

func writeJSON(w io.Writer, v any) error {
	enc := json.NewEncoder(w)
	enc.SetIndent("", "  ")
	return enc.Encode(v)
}

// servicesOf turns compose's rows into the report's.
func servicesOf(rows []docker.PS) []ServiceStatus {
	out := make([]ServiceStatus, 0, len(rows))
	for _, r := range rows {
		out = append(out, ServiceStatus{
			Service:  r.Service,
			State:    r.State,
			Health:   r.Health,
			Uptime:   uptimeOf(r.Status),
			Restarts: r.RestartCount,
		})
	}
	return out
}

// renderServices is the container table: state and health share a column.
func renderServices(t *ui.Term, services []ServiceStatus) string {
	rows := make([][]string, 0, len(services))
	for _, s := range services {
		st := s.State
		if s.Health != "" {
			st += "/" + s.Health
		}
		rows = append(rows, []string{s.Service, st, s.Uptime, strconv.Itoa(s.Restarts)})
	}
	th := t.Theme
	return t.Table([]string{"Service", "State", "Uptime", "Restarts"}, rows, func(row, col int, cell string) lipgloss.Style {
		s := services[row]
		switch col {
		case 0:
			return th.Code
		case 1:
			if s.Health != "" && s.State == "running" {
				return th.State(s.Health)
			}
			return th.State(s.State)
		case 3:
			if s.Restarts > 0 {
				return th.Warn
			}
			return th.Muted
		}
		return th.Text
	})
}

// probesOf checks the core's auth config and each running sidecar's /healthz,
// all at once: each probe is a docker exec, and in turn they added up to
// seconds. Only running containers are probed: a stopped one has no answer
// worth waiting for.
func probesOf(ctx context.Context, probe func(context.Context, string) bool, rows []docker.PS) []ProbeResult {
	out := []ProbeResult{{Service: "core", URL: coreConfigURL}}
	for _, r := range rows {
		url := healthzURL(r.Service)
		if r.State != "running" || url == "" {
			continue
		}
		out = append(out, ProbeResult{Service: r.Service, URL: url})
	}
	var wg sync.WaitGroup
	for i := range out {
		wg.Go(func() { out[i].OK = probe(ctx, out[i].URL) })
	}
	wg.Wait()
	return out
}

// renderProbes lists each probe with its result, URLs in one column.
func renderProbes(t *ui.Term, probes []ProbeResult) string {
	if !t.Rich {
		var b strings.Builder
		tw := tabwriter.NewWriter(&b, 0, 0, 2, ' ', 0)
		for _, p := range probes {
			fmt.Fprintf(tw, "%s\t%s\t%s\n", p.Service, p.URL, probeWord(p.OK))
		}
		_ = tw.Flush()
		return b.String()
	}
	th := t.Theme
	w := 0
	for _, p := range probes {
		w = max(w, len(p.Service))
	}
	var b strings.Builder
	b.WriteString(t.Heading("Health probes"))
	for _, p := range probes {
		sym, st := th.OK.Render(ui.SymOK), th.OK
		if !p.OK {
			sym, st = th.Err.Render(ui.SymFail), th.Err
		}
		fmt.Fprintf(&b, "%s %s %s %s\n", sym, th.Code.Width(w).Render(p.Service),
			st.Render(probeWord(p.OK)), th.Faint.Render(p.URL))
	}
	return b.String()
}

func probeWord(ok bool) string {
	if ok {
		return "ok"
	}
	return "unreachable"
}

// probeReply reads the status code curl printed with -w. Split from the command
// so the parsing is testable without a container.
func probeReply(out string) bool {
	code := strings.TrimSpace(out)
	return len(code) == 3 && strings.HasPrefix(code, "2")
}

// uptimeOf drops the health suffix compose appends: "Up 3 minutes
// (healthy)" is "Up 3 minutes", health having its own column.
func uptimeOf(status string) string {
	if i := strings.Index(status, " ("); i > 0 {
		return strings.TrimSpace(status[:i])
	}
	return status
}

// skippedOf lists the optional pieces a run can leave unset, so a missing
// feature reads as a choice rather than a bug. A credential is only missing
// when its value in core/.env is blank: the keys alone say nothing, and
// reporting a configured install as skipped was the whole bug.
func skippedOf(h home.Home, s *state.State) []string {
	var skipped []string
	if !s.Notifications.Enabled {
		skipped = append(skipped, "notifications disabled")
	}
	if !s.Mapping.Enabled {
		skipped = append(skipped, "repository mapping disabled: type the full https:// repository URL")
	}
	core := render.ReadEnv(h.CoreEnv())
	for _, key := range tui.RequiredEnvKeys(s) {
		if core[key] == "" {
			skipped = append(skipped, "llm credential not configured: "+key)
		}
	}
	return skipped
}
