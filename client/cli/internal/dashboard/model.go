// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package dashboard

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"strings"
	"time"

	"charm.land/bubbles/v2/help"
	"charm.land/bubbles/v2/key"
	"charm.land/bubbles/v2/spinner"
	tea "charm.land/bubbletea/v2"
	"charm.land/lipgloss/v2"
	"github.com/charmbracelet/x/ansi"

	"github.com/InditexTech/kumoss/client/cli/internal/buildinfo"
	"github.com/InditexTech/kumoss/client/cli/internal/pipeline"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
)

type tab int

const (
	tabStatus tab = iota
	tabLogs
	tabDoctor
	tabConfig
)

var tabNames = []string{"Status", "Logs", "Doctor", "Config"}

// refreshEvery is how often the status tab asks compose again. Each refresh
// is a ps and a handful of parallel probes.
var refreshEvery = 5 * time.Second

// actionTimeout bounds one action; a pull-free up or a stop is well inside it.
const actionTimeout = 5 * time.Minute

// Model is the dashboard.
type Model struct {
	b      Backend
	ctx    context.Context
	keys   keyMap
	helpM  help.Model
	th     *ui.Theme
	dark   bool
	width  int
	height int
	tab    tab

	status    *pipeline.StatusReport
	statusErr error
	// notInstalled is set while the home has no kumoss.yaml: the status tab
	// points at the wizard instead, and stack up is refused.
	notInstalled  bool
	statusAt      time.Time
	loadingStatus bool
	selected      int

	spin      spinner.Model
	busy      string // the action in flight, "" when idle
	toast     string
	toastKind string
	toastTail string // the end of a failed action's output
	toastAt   time.Time

	// bodyH is the height left for the tab's body once the header, the
	// status line and the help are drawn; View measures it every frame.
	bodyH int

	confirm *confirmModal

	logs logsState

	doctor        *pipeline.DoctorReport
	doctorErr     error
	loadingDoctor bool
	doctorScroll  int

	cfgSel int

	// now is the clock behind "updated hh:mm:ss"; the tests pin it.
	now func() time.Time
}

// New builds the dashboard over b. dark picks the palette until the terminal
// reports its background.
func New(ctx context.Context, b Backend, dark bool) *Model {
	th := ui.NewTheme(dark)
	m := &Model{
		b:     b,
		ctx:   ctx,
		keys:  newKeyMap(),
		helpM: help.New(),
		th:    th,
		dark:  dark,
		spin:  spinner.New(spinner.WithSpinner(spinner.MiniDot), spinner.WithStyle(th.Accent)),
		width: ui.DefaultWidth, height: 24,
		now: time.Now,
	}
	m.applyTheme()
	m.logs = newLogsState()
	return m
}

func (m *Model) applyTheme() {
	p := m.th.P
	m.helpM.Styles.ShortKey = lipgloss.NewStyle().Foreground(p.Muted)
	m.helpM.Styles.ShortDesc = lipgloss.NewStyle().Foreground(p.Faint)
	m.helpM.Styles.ShortSeparator = lipgloss.NewStyle().Foreground(p.Faint)
	m.helpM.Styles.FullKey = m.helpM.Styles.ShortKey
	m.helpM.Styles.FullDesc = m.helpM.Styles.ShortDesc
	m.helpM.Styles.FullSeparator = m.helpM.Styles.ShortSeparator
	m.helpM.Styles.Ellipsis = m.helpM.Styles.ShortSeparator
	m.spin.Style = m.th.Accent
}

type (
	statusMsg struct {
		report    *pipeline.StatusReport
		installed bool
		err       error
	}
	doctorMsg struct {
		report *pipeline.DoctorReport
		err    error
	}
	tickMsg       struct{}
	actionDoneMsg struct {
		title string
		err   error
		tail  string
	}
	execDoneMsg struct {
		what string
		err  error
	}
	toastClearMsg struct{ at time.Time }
)

func (m *Model) Init() tea.Cmd {
	return tea.Batch(m.refreshStatus(), m.spin.Tick, tea.RequestBackgroundColor, tick())
}

func tick() tea.Cmd {
	return tea.Tick(refreshEvery, func(time.Time) tea.Msg { return tickMsg{} })
}

func (m *Model) refreshStatus() tea.Cmd {
	if m.loadingStatus {
		return nil
	}
	m.loadingStatus = true
	return func() tea.Msg {
		ctx, cancel := context.WithTimeout(m.ctx, 30*time.Second)
		defer cancel()
		installed := m.b.Installed()
		r, err := m.b.Status(ctx)
		return statusMsg{r, installed, err}
	}
}

func (m *Model) refreshDoctor() tea.Cmd {
	if m.loadingDoctor {
		return nil
	}
	m.loadingDoctor = true
	return func() tea.Msg {
		ctx, cancel := context.WithTimeout(m.ctx, time.Minute)
		defer cancel()
		r, err := m.b.Doctor(ctx)
		return doctorMsg{r, err}
	}
}

// run starts an action on the services, or on the stack when none is named.
func (m *Model) run(a Action, services ...string) tea.Cmd {
	if m.busy != "" {
		return m.flash("warn", "Still busy: "+m.busy)
	}
	title := actionTitle(a, services)
	m.busy = title
	m.toast = ""
	return func() tea.Msg {
		ctx, cancel := context.WithTimeout(m.ctx, actionTimeout)
		defer cancel()
		var out bytes.Buffer
		err := m.b.Do(ctx, a, &out, services...)
		return actionDoneMsg{title: title, err: err, tail: lastLines(out.String(), 6)}
	}
}

func actionTitle(a Action, services []string) string {
	target := "the stack"
	if len(services) > 0 {
		target = strings.Join(services, ", ")
	}
	switch a {
	case ActionUp:
		return "Starting the stack"
	case ActionDown:
		return "Stopping and removing the stack"
	case ActionStart:
		return "Starting " + target
	case ActionStop:
		return "Stopping " + target
	case ActionRestart:
		return "Restarting " + target
	case ActionRecreate:
		return "Recreating " + target
	}
	return string(a) + " " + target
}

// flash shows a message in the footer for a few seconds; an error stays
// longer, it may need reading.
func (m *Model) flash(kind, text string) tea.Cmd {
	m.toast, m.toastKind, m.toastTail = text, kind, ""
	at := time.Now()
	m.toastAt = at
	d := 6 * time.Second
	if kind == "err" {
		d = 20 * time.Second
	}
	return tea.Tick(d, func(time.Time) tea.Msg { return toastClearMsg{at} })
}

// selectedService is the service under the cursor on the status tab.
func (m *Model) selectedService() string {
	if m.status == nil || len(m.status.Services) == 0 {
		return ""
	}
	return m.status.Services[min(m.selected, len(m.status.Services)-1)].Service
}

func (m *Model) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	// A confirm dialog takes every key until it is answered.
	if m.confirm != nil {
		if _, ok := msg.(tea.KeyPressMsg); ok {
			return m, m.confirm.update(msg)
		}
	}

	switch msg := msg.(type) {
	case tea.WindowSizeMsg:
		m.width, m.height = msg.Width, msg.Height
		m.helpM.SetWidth(msg.Width - 2)
		return m, nil

	case tea.BackgroundColorMsg:
		if _, ok := ui.ThemeOverride(); ok {
			return m, nil // KUMOSS_THEME beats what the terminal reports
		}
		m.dark = msg.IsDark()
		m.th = ui.NewTheme(m.dark)
		m.applyTheme()
		return m, nil

	case tea.KeyPressMsg:
		return m, m.handleKey(msg)

	case tickMsg:
		return m, tea.Batch(m.refreshStatus(), tick())

	case statusMsg:
		m.loadingStatus = false
		m.statusErr = msg.err
		m.notInstalled = !msg.installed
		if msg.err == nil {
			m.status = msg.report
			m.statusAt = m.now()
			if n := len(m.status.Services); m.selected >= n {
				m.selected = max(0, n-1)
			}
			m.logs.setServices(m.serviceNames())
		}
		return m, nil

	case doctorMsg:
		m.loadingDoctor = false
		m.doctor, m.doctorErr = msg.report, msg.err
		return m, nil

	case actionDoneMsg:
		m.busy = ""
		var cmd tea.Cmd
		if msg.err != nil {
			cmd = m.flash("err", msg.title+" failed: "+firstLine(msg.err.Error()))
			m.toastTail = msg.tail
		} else {
			cmd = m.flash("ok", msg.title+": done")
		}
		return m, tea.Batch(cmd, m.refreshStatus())

	case execDoneMsg:
		var cmd tea.Cmd
		if msg.err != nil {
			cmd = m.flash("err", msg.what+" ended: "+msg.err.Error())
		} else {
			cmd = m.flash("ok", msg.what+": done")
		}
		m.doctor = nil
		return m, tea.Batch(cmd, m.refreshStatus(), tea.RequestWindowSize)

	case confirmedMsg:
		m.confirm = nil
		if msg.ok {
			return m, m.run(msg.action, msg.services...)
		}
		return m, nil

	case toastClearMsg:
		// Only the message this timer was started for: a newer one has
		// its own.
		if msg.at.Equal(m.toastAt) {
			m.toast, m.toastTail = "", ""
		}
		return m, nil

	case logBatchMsg:
		return m, m.logs.receive(msg)

	case restartLogsMsg:
		if m.tab == tabLogs {
			return m, m.logs.start(m.ctx, m.b)
		}
		return m, nil

	case tea.MouseWheelMsg:
		switch m.tab {
		case tabLogs:
			var cmd tea.Cmd
			m.logs.vp, cmd = m.logs.vp.Update(msg)
			m.logs.follow = m.logs.vp.AtBottom()
			return m, cmd
		case tabDoctor:
			if msg.Button == tea.MouseWheelUp {
				m.doctorScroll = max(0, m.doctorScroll-3)
			} else {
				m.doctorScroll += 3
			}
		}
		return m, nil

	case spinner.TickMsg:
		var cmd tea.Cmd
		m.spin, cmd = m.spin.Update(msg)
		return m, cmd
	}

	if m.confirm != nil {
		return m, m.confirm.update(msg)
	}
	return m, nil
}

func (m *Model) handleKey(msg tea.KeyPressMsg) tea.Cmd {
	k := m.keys
	// The log filter owns the keyboard while it is typed into.
	if m.tab == tabLogs && m.logs.searching {
		return m.logs.updateSearch(msg)
	}
	switch {
	case key.Matches(msg, k.Quit):
		m.logs.stop()
		return tea.Quit
	case key.Matches(msg, k.Help):
		m.helpM.ShowAll = !m.helpM.ShowAll
		return nil
	case key.Matches(msg, k.Tab):
		return m.switchTab((m.tab + 1) % tab(len(tabNames)))
	case key.Matches(msg, k.PrevTab):
		return m.switchTab((m.tab + tab(len(tabNames)) - 1) % tab(len(tabNames)))
	}
	if s := msg.String(); len(s) == 1 && s[0] >= '1' && s[0] <= '4' {
		return m.switchTab(tab(s[0] - '1'))
	}
	switch m.tab {
	case tabStatus:
		return m.statusKey(msg)
	case tabLogs:
		return m.logs.key(msg, k)
	case tabDoctor:
		return m.doctorKey(msg)
	case tabConfig:
		return m.configKey(msg)
	}
	return nil
}

func (m *Model) switchTab(t tab) tea.Cmd {
	if t == m.tab {
		return nil
	}
	m.tab = t
	switch t {
	case tabLogs:
		return m.logs.start(m.ctx, m.b)
	case tabDoctor:
		if m.doctor == nil {
			return m.refreshDoctor()
		}
	}
	return nil
}

func (m *Model) statusKey(msg tea.KeyPressMsg) tea.Cmd {
	k := m.keys
	svc := m.selectedService()
	n := 0
	if m.status != nil {
		n = len(m.status.Services)
	}
	switch {
	case key.Matches(msg, k.Up):
		m.selected = max(0, m.selected-1)
	case key.Matches(msg, k.Down):
		m.selected = min(max(0, n-1), m.selected+1)
	case key.Matches(msg, k.Refresh):
		return m.refreshStatus()
	case key.Matches(msg, k.Logs):
		if svc != "" {
			m.logs.selectService(svc)
		}
		m.tab = tabLogs
		return m.logs.start(m.ctx, m.b)
	case key.Matches(msg, k.Start) && svc != "":
		return m.run(ActionStart, svc)
	case key.Matches(msg, k.Restart) && svc != "":
		return m.run(ActionRestart, svc)
	case key.Matches(msg, k.Stop) && svc != "":
		return m.ask(ActionStop, "Stop "+svc+"?", "The container is kept; s starts it again.", svc)
	case key.Matches(msg, k.Recreate) && svc != "":
		return m.ask(ActionRecreate, "Recreate "+svc+"?",
			"The container is replaced, picking up any changed .env or mounted file.", svc)
	case key.Matches(msg, k.StackUp):
		if m.notInstalled {
			return m.flash("err", "Kumoss is not installed here yet: press i to run the init wizard.")
		}
		return m.run(ActionUp)
	case key.Matches(msg, k.StackDown):
		return m.ask(ActionDown, "Stop and remove every container?",
			"The data volumes are kept; u starts the stack again.")
	case key.Matches(msg, k.Init):
		return m.exec("init", "init")
	}
	return nil
}

func (m *Model) doctorKey(msg tea.KeyPressMsg) tea.Cmd {
	switch {
	case key.Matches(msg, m.keys.Refresh):
		return m.refreshDoctor()
	case key.Matches(msg, m.keys.Up):
		m.doctorScroll = max(0, m.doctorScroll-1)
	case key.Matches(msg, m.keys.Down):
		m.doctorScroll++
	}
	return nil
}

func (m *Model) configKey(msg tea.KeyPressMsg) tea.Cmd {
	sections := m.b.Sections()
	switch {
	case key.Matches(msg, m.keys.Up):
		m.cfgSel = max(0, m.cfgSel-1)
	case key.Matches(msg, m.keys.Down):
		m.cfgSel = min(len(sections)-1, m.cfgSel+1)
	case key.Matches(msg, m.keys.Edit) && len(sections) > 0:
		name := sections[m.cfgSel].Name
		return m.exec("kumoss config "+name, "config", name)
	case key.Matches(msg, m.keys.Init):
		return m.exec("kumoss init", "init")
	}
	return nil
}

// exec hands the terminal to this CLI: the wizard, its diff and its confirm
// run exactly as they do from the shell, and the dashboard comes back after.
func (m *Model) exec(what string, args ...string) tea.Cmd {
	if m.busy != "" {
		return m.flash("warn", "Still busy: "+m.busy)
	}
	m.logs.stop()
	return tea.ExecProcess(m.b.Command(args...), func(err error) tea.Msg {
		return execDoneMsg{what: what, err: err}
	})
}

// ask opens the confirm dialog for a destructive action.
func (m *Model) ask(a Action, question, detail string, services ...string) tea.Cmd {
	if m.busy != "" {
		return m.flash("warn", "Still busy: "+m.busy)
	}
	m.confirm = newConfirm(a, question, detail, services, m.dark)
	return m.confirm.init()
}

func (m *Model) serviceNames() []string {
	if m.status == nil {
		return nil
	}
	names := make([]string, 0, len(m.status.Services))
	for _, s := range m.status.Services {
		names = append(names, s.Service)
	}
	return names
}

// bodyWidth is the width inside the page's padding.
func (m *Model) bodyWidth() int { return max(20, m.width-4) }

// View lays out a header line, a tab bar, the body, a status line and the
// help. The chrome is drawn first so the body gets exactly the rows left,
// whatever the help and the status line take this frame.
func (m *Model) View() tea.View {
	header, tabs := m.viewHeader(), m.viewTabs()
	statusLine, helpView := m.viewStatusLine(), m.helpM.View(m.help())
	chrome := lipgloss.Height(header) + lipgloss.Height(tabs) + lipgloss.Height(statusLine) + lipgloss.Height(helpView)
	m.bodyH = max(3, m.height-chrome)
	if w, h := m.bodyWidth(), m.bodyH-2; m.logs.vp.Width() != w || m.logs.vp.Height() != h {
		m.logs.resize(w, h)
	}

	var body string
	switch m.tab {
	case tabStatus:
		body = m.viewStatus()
	case tabLogs:
		body = m.logs.view(m.th, m.bodyWidth())
	case tabDoctor:
		body = m.viewDoctor()
	case tabConfig:
		body = m.viewConfig()
	}
	body = lipgloss.NewStyle().Width(m.bodyWidth()).Height(m.bodyH).MaxHeight(m.bodyH).Render(body)

	page := lipgloss.JoinVertical(lipgloss.Left, header, tabs, body, statusLine, helpView)
	page = lipgloss.NewStyle().Padding(0, 1).Render(page)
	if m.confirm != nil {
		page = overlay(page, m.confirm.view(m.th), m.width, m.height)
	}
	v := tea.NewView(page)
	v.AltScreen = true
	v.MouseMode = tea.MouseModeCellMotion
	v.WindowTitle = "kumoss"
	return v
}

func (m *Model) viewHeader() string {
	th := m.th
	left := th.Title.Render("◆ kumoss") + " " + th.Badge.Render(buildinfo.Version) + " " +
		th.Muted.Render("stack ") + th.Code.Render(buildinfo.KumossTag())
	right := th.Faint.Render(m.b.Home())
	gap := max(1, m.width-2-lipgloss.Width(left)-lipgloss.Width(right))
	return left + strings.Repeat(" ", gap) + right
}

func (m *Model) viewTabs() string {
	th := m.th
	var parts []string
	for i, name := range tabNames {
		label := fmt.Sprintf("%d %s", i+1, name)
		if tab(i) == m.tab {
			parts = append(parts, th.Badge.Render(label))
		} else {
			parts = append(parts, th.Muted.Padding(0, 1).Render(label))
		}
	}
	bar := strings.Join(parts, " ")
	rule := th.Faint.Render(strings.Repeat("─", max(0, m.width-2)))
	return "\n" + bar + "\n" + rule
}

func (m *Model) viewStatusLine() string {
	th := m.th
	rule := th.Faint.Render(strings.Repeat("─", max(0, m.width-2)))
	var line string
	switch {
	case m.busy != "":
		line = m.spin.View() + " " + th.Text.Render(m.busy+"…")
	case m.toast != "":
		switch m.toastKind {
		case "ok":
			line = th.OK.Render(ui.SymOK + " " + m.toast)
		case "err":
			line = th.Err.Render(ui.SymFail + " " + m.toast)
			if m.toastTail != "" {
				line += "\n" + th.Faint.Render(indentLines(m.toastTail, "  "))
			}
		default:
			line = th.Warn.Render(ui.SymWarn + " " + m.toast)
		}
	case m.loadingStatus || m.loadingDoctor:
		line = m.spin.View() + " " + th.Muted.Render("refreshing…")
	case !m.statusAt.IsZero():
		line = th.Faint.Render("updated " + m.statusAt.Format(time.TimeOnly) + ", every " + refreshEvery.String())
	}
	return rule + "\n" + line
}

func firstLine(s string) string {
	if i := strings.IndexByte(s, '\n'); i >= 0 {
		return s[:i]
	}
	return s
}

func lastLines(s string, n int) string {
	lines := strings.Split(strings.TrimRight(s, "\n"), "\n")
	return strings.Join(lines[max(0, len(lines)-n):], "\n")
}

func indentLines(s, prefix string) string {
	lines := strings.Split(s, "\n")
	for i := range lines {
		lines[i] = prefix + lines[i]
	}
	return strings.Join(lines, "\n")
}

// overlay draws box centred over page, line by line, keeping the page
// visible around it.
func overlay(page, box string, width, height int) string {
	lines := strings.Split(page, "\n")
	for len(lines) < height {
		lines = append(lines, "")
	}
	boxLines := strings.Split(box, "\n")
	bw := lipgloss.Width(box)
	x := max(0, (width-bw)/2)
	y := max(0, (height-len(boxLines))/2)
	for i, bl := range boxLines {
		if y+i >= len(lines) {
			break
		}
		line := lines[y+i]
		left := ansi.Truncate(line, x, "")
		if pad := x - ansi.StringWidth(left); pad > 0 {
			left += strings.Repeat(" ", pad)
		}
		lines[y+i] = left + bl + ansi.TruncateLeft(line, x+bw, "")
	}
	return strings.Join(lines, "\n")
}

// Run opens the dashboard on the terminal until the user quits.
func Run(ctx context.Context, b Backend, dark bool) error {
	defer ui.QuietLog(io.Discard)()
	_, err := tea.NewProgram(New(ctx, b, dark), tea.WithContext(ctx)).Run()
	if errors.Is(err, tea.ErrProgramKilled) && ctx.Err() != nil {
		return nil
	}
	return err
}
