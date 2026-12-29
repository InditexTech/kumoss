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
	"os"
	"os/signal"
	"strings"
	"sync"
	"time"

	"charm.land/bubbles/v2/spinner"
	tea "charm.land/bubbletea/v2"
	"charm.land/lipgloss/v2"
	"github.com/charmbracelet/x/ansi"
)

// Step is one long-running part of a command: a pull, an up, a recreate. Run
// writes the raw tool output to out; the runner decides whether anyone sees it.
type Step struct {
	Title string
	Run   func(ctx context.Context, out io.Writer) error
}

// StepOptions tunes RunSteps.
type StepOptions struct {
	// Verbose streams every step's raw output instead of hiding it behind a
	// spinner.
	Verbose bool
	// Raw receives the raw output when it is shown: in plain or verbose mode.
	// nil means the Term's own writer.
	Raw io.Writer
}

var errInterrupted = errors.New("interrupted")

// tailLines is how much of a failed step's hidden output is shown.
const tailLines = 20

// RunSteps runs the steps in order and stops at the first failure.
//
// On a rich terminal each step is a spinner with the latest output line under
// it, turning into a check with its duration; a failure shows the last lines
// of the hidden output, so the error is never lost. Verbose mode and plain
// output stream the raw output as it comes, which is what the CLI always did.
func (t *Term) RunSteps(ctx context.Context, steps []Step, o StepOptions) error {
	raw := o.Raw
	if raw == nil {
		raw = t.W
	}
	if !t.Rich || o.Verbose {
		for _, s := range steps {
			if t.Rich {
				t.Println(t.Theme.Title.Render(SymArrow+" ") + t.Theme.Heading.Render(s.Title))
			}
			if err := s.Run(ctx, raw); err != nil {
				return err
			}
		}
		return nil
	}

	// The steps get their own context, so Ctrl-C stops the tool and the
	// program still draws the step it stopped. The spinner reads no input:
	// the terminal stays in cooked mode, Ctrl-C arrives as SIGINT, and no
	// terminal query is left for its reply to be echoed after the spinner.
	stepCtx, cancel := signal.NotifyContext(ctx, os.Interrupt)
	defer cancel()
	m := newStepsModel(t, steps)
	p := tea.NewProgram(m, tea.WithContext(ctx), tea.WithOutput(t.W), tea.WithInput(nil))
	m.send = p.Send
	go m.run(stepCtx)
	final, err := p.Run()
	if fm, ok := final.(*stepsModel); ok {
		m = fm
	}
	if m.err != nil {
		if tail := m.log.tail(tailLines); tail != "" {
			t.Println(t.Theme.Box.BorderForeground(t.Theme.P.Err).
				Width(min(t.Width, 100)).
				Render(t.Theme.Muted.Render("last output") + "\n" + tail))
		}
		return m.err
	}
	if err != nil && !errors.Is(err, tea.ErrProgramKilled) {
		return err
	}
	if stepCtx.Err() != nil {
		return errInterrupted
	}
	return nil
}

type stepState int

const (
	stepPending stepState = iota
	stepRunning
	stepDone
	stepFailed
)

type (
	stepStartMsg struct{ i int }
	stepEndMsg   struct {
		i   int
		err error
	}
	stepLineMsg  string
	stepsDoneMsg struct{}
)

type stepsModel struct {
	t       *Term
	steps   []Step
	state   []stepState
	took    []time.Duration
	started time.Time
	spin    spinner.Model
	last    string
	log     *lineLog
	err     error
	send    func(tea.Msg)
}

func newStepsModel(t *Term, steps []Step) *stepsModel {
	return &stepsModel{
		t:     t,
		steps: steps,
		state: make([]stepState, len(steps)),
		took:  make([]time.Duration, len(steps)),
		spin:  spinner.New(spinner.WithSpinner(spinner.MiniDot), spinner.WithStyle(t.Theme.Accent)),
		log:   &lineLog{},
	}
}

// run executes the steps off the UI goroutine and reports back by message.
func (m *stepsModel) run(ctx context.Context) {
	w := &lineWriter{log: m.log, emit: func(s string) { m.send(stepLineMsg(s)) }}
	for i, s := range m.steps {
		m.send(stepStartMsg{i})
		err := s.Run(ctx, w)
		w.flush()
		m.send(stepEndMsg{i, err})
		if err != nil {
			return
		}
	}
	m.send(stepsDoneMsg{})
}

func (m *stepsModel) Init() tea.Cmd { return m.spin.Tick }

func (m *stepsModel) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	switch msg := msg.(type) {
	case stepStartMsg:
		m.state[msg.i] = stepRunning
		m.started = time.Now()
		m.last = ""
	case stepLineMsg:
		m.last = string(msg)
	case stepEndMsg:
		m.took[msg.i] = time.Since(m.started).Round(100 * time.Millisecond)
		if msg.err != nil {
			m.state[msg.i] = stepFailed
			m.err = msg.err
			return m, tea.Quit
		}
		m.state[msg.i] = stepDone
	case stepsDoneMsg:
		return m, tea.Quit
	case spinner.TickMsg:
		var cmd tea.Cmd
		m.spin, cmd = m.spin.Update(msg)
		return m, cmd
	}
	return m, nil
}

func (m *stepsModel) View() tea.View {
	th := m.t.Theme
	var b strings.Builder
	for i, s := range m.steps {
		switch m.state[i] {
		case stepPending:
			b.WriteString(th.Faint.Render(SymPending+" "+s.Title) + "\n")
		case stepRunning:
			elapsed := time.Since(m.started).Truncate(time.Second)
			b.WriteString(m.spin.View() + " " + th.Text.Render(s.Title) + " " + th.Faint.Render(elapsed.String()) + "\n")
			if m.last != "" {
				line := ansi.Truncate(ansi.Strip(m.last), max(10, m.t.Width-6), "…")
				b.WriteString(th.Faint.Render("  "+lipgloss.NewStyle().Render("╰ "+line)) + "\n")
			}
		case stepDone:
			b.WriteString(th.OK.Render(SymOK) + " " + th.Text.Render(s.Title) + " " + th.Faint.Render(m.took[i].String()) + "\n")
		case stepFailed:
			b.WriteString(th.Err.Render(SymFail+" "+s.Title) + " " + th.Faint.Render(m.took[i].String()) + "\n")
		}
	}
	return tea.NewView(b.String())
}

// lineLog keeps the hidden output so a failure can show its tail.
type lineLog struct {
	mu    sync.Mutex
	lines []string
}

func (l *lineLog) add(s string) {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.lines = append(l.lines, s)
	if len(l.lines) > 500 {
		l.lines = l.lines[len(l.lines)-500:]
	}
}

func (l *lineLog) tail(n int) string {
	l.mu.Lock()
	defer l.mu.Unlock()
	from := max(0, len(l.lines)-n)
	return strings.Join(l.lines[from:], "\n")
}

// lineWriter splits raw output into lines. Compose redraws its progress with
// carriage returns, so a CR ends a line as well.
type lineWriter struct {
	mu   sync.Mutex
	buf  bytes.Buffer
	log  *lineLog
	emit func(string)
}

func (w *lineWriter) Write(p []byte) (int, error) {
	w.mu.Lock()
	defer w.mu.Unlock()
	for _, c := range p {
		if c == '\n' || c == '\r' {
			w.line()
			continue
		}
		w.buf.WriteByte(c)
	}
	return len(p), nil
}

func (w *lineWriter) flush() {
	w.mu.Lock()
	defer w.mu.Unlock()
	w.line()
}

func (w *lineWriter) line() {
	s := strings.TrimSpace(ansi.Strip(w.buf.String()))
	w.buf.Reset()
	if s == "" {
		return
	}
	w.log.add(s)
	if w.emit != nil {
		w.emit(s)
	}
}

// Elapsed formats a duration for a summary line.
func Elapsed(d time.Duration) string {
	return fmt.Sprint(d.Round(100 * time.Millisecond))
}

// Spin runs fn behind a one-line spinner that disappears when it returns:
// for collecting a report, where the report itself is the result. Plain output
// runs fn with no decoration.
func (t *Term) Spin(ctx context.Context, title string, fn func(ctx context.Context) error) error {
	if !t.Rich {
		return fn(ctx)
	}
	m := &spinModel{t: t, title: title,
		spin: spinner.New(spinner.WithSpinner(spinner.MiniDot), spinner.WithStyle(t.Theme.Accent))}
	// No input, as in RunSteps: Ctrl-C is SIGINT, which cancels fn.
	fnCtx, cancel := signal.NotifyContext(ctx, os.Interrupt)
	defer cancel()
	p := tea.NewProgram(m, tea.WithContext(ctx), tea.WithOutput(t.W), tea.WithInput(nil))
	result := make(chan error, 1)
	go func() {
		result <- fn(fnCtx)
		p.Send(spinDoneMsg{})
	}()
	if _, err := p.Run(); err != nil {
		return err
	}
	if err := <-result; err != nil {
		if fnCtx.Err() != nil && ctx.Err() == nil {
			return errInterrupted
		}
		return err
	}
	return nil
}

type spinDoneMsg struct{}

type spinModel struct {
	t     *Term
	title string
	spin  spinner.Model
	done  bool
}

func (m *spinModel) Init() tea.Cmd { return m.spin.Tick }

func (m *spinModel) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	switch msg := msg.(type) {
	case spinDoneMsg:
		m.done = true
		return m, tea.Quit
	case spinner.TickMsg:
		var cmd tea.Cmd
		m.spin, cmd = m.spin.Update(msg)
		return m, cmd
	}
	return m, nil
}

func (m *spinModel) View() tea.View {
	if m.done {
		return tea.NewView("")
	}
	return tea.NewView(m.spin.View() + " " + m.t.Theme.Muted.Render(m.title) + "\n")
}
