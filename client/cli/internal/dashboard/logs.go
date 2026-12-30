// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package dashboard

import (
	"bytes"
	"context"
	"hash/fnv"
	"image/color"
	"strings"
	"sync"
	"unicode/utf8"

	"charm.land/bubbles/v2/key"
	"charm.land/bubbles/v2/textinput"
	"charm.land/bubbles/v2/viewport"
	tea "charm.land/bubbletea/v2"
	"charm.land/lipgloss/v2"
	"github.com/charmbracelet/x/ansi"

	"github.com/InditexTech/kumoss/client/cli/internal/ui"
)

// maxLogLines bounds the buffer: a followed stream never ends.
const maxLogLines = 5000

// logBatchMsg carries the lines read since the last batch. gen ties it to the
// stream it came from, so a batch from a stream already replaced is dropped.
type logBatchMsg struct {
	gen   int
	lines []string
	done  bool
	err   error
}

type logEvent struct {
	line string
	err  error
	done bool
}

// logsState is the log tab: one stream at a time, for one service or all.
type logsState struct {
	services []string
	current  int // 0 is every service; i is services[i-1]

	lines  []logLine
	vp     viewport.Model
	follow bool

	searching bool
	input     textinput.Model
	filter    string

	gen     int
	cancel  context.CancelFunc
	ch      chan logEvent
	running bool
	ended   bool
	err     error
	nameW   int
}

type logLine struct{ service, text string }

func newLogsState() logsState {
	in := textinput.New()
	in.Prompt = "/ "
	in.Placeholder = "filter the lines"
	return logsState{vp: viewport.New(), follow: true, input: in}
}

func (l *logsState) resize(w, h int) {
	l.vp.SetWidth(w)
	l.vp.SetHeight(max(3, h))
	l.input.SetWidth(max(10, w/2))
	l.render()
}

// setServices updates the service list from a status refresh, keeping the
// one selected when it is still there.
func (l *logsState) setServices(names []string) {
	sel := l.service()
	l.services = names
	l.current = 0
	for i, n := range names {
		if n == sel {
			l.current = i + 1
		}
	}
}

func (l *logsState) service() string {
	if l.current == 0 || l.current > len(l.services) {
		return ""
	}
	return l.services[l.current-1]
}

func (l *logsState) selectService(name string) {
	for i, n := range l.services {
		if n == name && l.current != i+1 {
			l.current = i + 1
			l.stop()
		}
	}
}

// start opens the stream for the selected service, unless it is open.
func (l *logsState) start(ctx context.Context, b Backend) tea.Cmd {
	if l.running {
		return nil
	}
	l.gen++
	l.lines, l.err, l.ended = nil, nil, false
	l.follow = true
	sctx, cancel := context.WithCancel(ctx)
	l.cancel = cancel
	l.running = true
	ch := make(chan logEvent, 4096)
	l.ch = ch
	svc := l.service()
	go func() {
		w := &chanWriter{ctx: sctx, ch: ch}
		err := b.Logs(sctx, w, svc)
		w.flush()
		w.send(logEvent{err: err, done: true})
		close(ch)
	}()
	l.render()
	return waitLogs(l.gen, ch)
}

// stop closes the stream; the next start opens a new one.
func (l *logsState) stop() {
	if l.cancel != nil {
		l.cancel()
	}
	l.running = false
}

// waitLogs blocks for the next line, then takes whatever else is already
// there: one message per batch, not per line, keeps a busy service cheap.
func waitLogs(gen int, ch chan logEvent) tea.Cmd {
	return func() tea.Msg {
		ev, ok := <-ch
		if !ok {
			return logBatchMsg{gen: gen, done: true}
		}
		msg := logBatchMsg{gen: gen}
		add := func(ev logEvent) bool {
			if ev.done {
				msg.done, msg.err = true, ev.err
				return false
			}
			msg.lines = append(msg.lines, ev.line)
			return true
		}
		if !add(ev) {
			return msg
		}
		for range 1000 {
			select {
			case ev, ok := <-ch:
				if !ok || !add(ev) {
					return msg
				}
			default:
				return msg
			}
		}
		return msg
	}
}

func (l *logsState) receive(msg logBatchMsg) tea.Cmd {
	if msg.gen != l.gen {
		return nil
	}
	for _, raw := range msg.lines {
		l.lines = append(l.lines, parseLogLine(raw))
	}
	if over := len(l.lines) - maxLogLines; over > 0 {
		l.lines = l.lines[over:]
	}
	if msg.done {
		l.running, l.ended, l.err = false, true, msg.err
	}
	l.render()
	if msg.done {
		return nil
	}
	return waitLogs(msg.gen, l.ch)
}

// parseLogLine splits compose's "core-1  | text" prefix off a line.
func parseLogLine(raw string) logLine {
	if i := strings.Index(raw, " | "); i > 0 {
		return logLine{service: strings.TrimSpace(raw[:i]), text: raw[i+3:]}
	}
	return logLine{text: raw}
}

func (l *logsState) key(msg tea.KeyPressMsg, k keyMap) tea.Cmd {
	switch {
	case key.Matches(msg, k.Search):
		l.searching = true
		return l.input.Focus()
	case key.Matches(msg, k.Follow):
		l.follow = !l.follow
		if l.follow {
			l.vp.GotoBottom()
		}
	case key.Matches(msg, k.NextService):
		l.current = (l.current + 1) % (len(l.services) + 1)
		l.stop()
		return l.restartCmd()
	case key.Matches(msg, k.PrevService):
		l.current = (l.current + len(l.services)) % (len(l.services) + 1)
		l.stop()
		return l.restartCmd()
	case key.Matches(msg, k.Up):
		l.follow = false
		l.vp.ScrollUp(1)
	case key.Matches(msg, k.Down):
		l.vp.ScrollDown(1)
	case key.Matches(msg, k.Top):
		l.follow = false
		l.vp.GotoTop()
	case key.Matches(msg, k.Bottom):
		l.follow = true
		l.vp.GotoBottom()
	case msg.String() == "pgup":
		l.follow = false
		l.vp.PageUp()
	case msg.String() == "pgdown":
		l.vp.PageDown()
	case msg.String() == "esc" && l.filter != "":
		l.filter = ""
		l.input.SetValue("")
		l.render()
	}
	return nil
}

// restartCmd asks the model to reopen the stream; see Model.Update.
func (l *logsState) restartCmd() tea.Cmd {
	return func() tea.Msg { return restartLogsMsg{} }
}

type restartLogsMsg struct{}

func (l *logsState) updateSearch(msg tea.KeyPressMsg) tea.Cmd {
	switch msg.String() {
	case "enter":
		l.searching = false
		l.input.Blur()
		return nil
	case "esc":
		l.searching = false
		l.input.Blur()
		l.input.SetValue("")
		l.filter = ""
		l.render()
		return nil
	}
	var cmd tea.Cmd
	l.input, cmd = l.input.Update(msg)
	l.filter = l.input.Value()
	l.render()
	return cmd
}

// render rebuilds the viewport's content from the buffer and the filter.
func (l *logsState) render() {
	l.nameW = 0
	for _, ln := range l.lines {
		l.nameW = max(l.nameW, len(ln.service))
	}
	var b strings.Builder
	needle := strings.ToLower(l.filter)
	for _, ln := range l.lines {
		if needle != "" && !strings.Contains(strings.ToLower(ln.service+" "+ln.text), needle) {
			continue
		}
		if ln.service != "" {
			c := serviceColor(ln.service)
			b.WriteString(lipgloss.NewStyle().Foreground(c).Width(l.nameW).Render(ln.service))
			b.WriteString(lipgloss.NewStyle().Foreground(c).Faint(true).Render(" │ "))
		}
		b.WriteString(highlight(ansi.Strip(ln.text), l.filter))
		b.WriteString("\n")
	}
	l.vp.SetContent(strings.TrimRight(b.String(), "\n"))
	if l.follow {
		l.vp.GotoBottom()
	}
}

func (l *logsState) view(th *ui.Theme, width int) string {
	var tabs []string
	names := append([]string{"all"}, l.services...)
	for i, n := range names {
		if i == l.current {
			tabs = append(tabs, th.Badge.Render(n))
		} else {
			tabs = append(tabs, th.Muted.Render(n))
		}
	}
	head := ansi.Truncate(strings.Join(tabs, " "), width, "…")

	var state string
	switch {
	case l.err != nil:
		state = th.Err.Render(ui.SymFail + " " + firstLine(l.err.Error()))
	case l.ended:
		state = th.Muted.Render("stream ended; ] or [ reopens it")
	case l.follow:
		state = th.OK.Render("● following")
	default:
		state = th.Warn.Render("❚❚ paused") + th.Faint.Render(" (f or G follows)")
	}
	if l.searching || l.filter != "" {
		state += "  " + l.input.View()
	}
	if len(l.lines) == 0 && l.err == nil {
		return head + "\n" + state + "\n\n" + th.Muted.Render("Waiting for log lines…")
	}
	return head + "\n" + state + "\n" + l.vp.View()
}

// highlight marks every case-insensitive match of needle in s.
func highlight(s, needle string) string {
	if needle == "" {
		return s
	}
	mark := lipgloss.NewStyle().Reverse(true)
	var b strings.Builder
	start := 0 // the first byte of s not written yet
	for i := 0; i < len(s); {
		if n := foldPrefix(s[i:], needle); n > 0 {
			b.WriteString(s[start:i] + mark.Render(s[i:i+n]))
			i += n
			start = i
			continue
		}
		_, size := utf8.DecodeRuneInString(s[i:])
		i += size
	}
	b.WriteString(s[start:])
	return b.String()
}

// foldPrefix is how many bytes of s match needle case-insensitively from its
// start, or 0. It compares rune by rune on s itself: lowering a string can
// change its byte length, so offsets into a lowered copy would not fit s.
func foldPrefix(s, needle string) int {
	i := 0
	for _, nr := range needle {
		if i >= len(s) {
			return 0
		}
		r, size := utf8.DecodeRuneInString(s[i:])
		if r != nr && !strings.EqualFold(string(r), string(nr)) {
			return 0
		}
		i += size
	}
	return i
}

// serviceColors are the hues a service name is drawn in; the name picks one,
// so a service keeps its colour across streams and sessions.
var serviceColors = []color.Color{
	lipgloss.Color("#8B87FF"), lipgloss.Color("#2DD4BF"), lipgloss.Color("#F472B6"),
	lipgloss.Color("#FBBF24"), lipgloss.Color("#60A5FA"), lipgloss.Color("#A3E635"),
	lipgloss.Color("#FB923C"), lipgloss.Color("#C084FC"), lipgloss.Color("#34D399"),
}

func serviceColor(name string) color.Color {
	h := fnv.New32a()
	_, _ = h.Write([]byte(strings.TrimRightFunc(name, func(r rune) bool { return r == '-' || (r >= '0' && r <= '9') })))
	return serviceColors[h.Sum32()%uint32(len(serviceColors))]
}

// chanWriter turns a byte stream into lines on a channel. Once its stream is
// replaced nobody reads the channel, so a send gives up when ctx ends rather
// than block the reader goroutine forever.
type chanWriter struct {
	mu  sync.Mutex
	buf bytes.Buffer
	ctx context.Context
	ch  chan logEvent
}

func (w *chanWriter) send(ev logEvent) {
	select {
	case w.ch <- ev:
	case <-w.ctx.Done():
	}
}

func (w *chanWriter) Write(p []byte) (int, error) {
	w.mu.Lock()
	defer w.mu.Unlock()
	w.buf.Write(p)
	for {
		i := bytes.IndexByte(w.buf.Bytes(), '\n')
		if i < 0 {
			return len(p), nil
		}
		line := string(w.buf.Next(i + 1))
		w.send(logEvent{line: strings.TrimRight(line, "\r\n")})
	}
}

func (w *chanWriter) flush() {
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.buf.Len() > 0 {
		w.send(logEvent{line: w.buf.String()})
		w.buf.Reset()
	}
}
