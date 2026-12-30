// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package ui

import (
	"io"
	"os"
	"strings"

	"charm.land/lipgloss/v2"
	"github.com/charmbracelet/colorprofile"
	"github.com/charmbracelet/x/term"
)

// DefaultWidth is the layout width when the terminal does not report one.
const DefaultWidth = 80

// maxWidth caps the layout: a report stretched across a 300-column terminal
// reads worse than one that stops at a comfortable line length.
const maxWidth = 120

// Term is one output stream and what it can show. Rich is the single switch
// every renderer reads: true draws the styled layout, false prints the plain
// text the CLI always printed, which is what a pipe or a test buffer gets.
type Term struct {
	// W is where styled text goes. It downsamples colour to what the stream
	// supports, and strips it entirely for a pipe or NO_COLOR, so a renderer
	// never decides that for itself.
	W io.Writer
	// Rich is true when W is a terminal: tables get borders, checks get
	// symbols, long steps get a spinner.
	Rich bool
	// Interactive is true when the input is a terminal too, so a prompt or a
	// full-screen view can take the keyboard.
	Interactive bool
	Dark        bool
	Width       int
	Theme       *Theme
	Profile     colorprofile.Profile
}

// Options overrides detection, for tests and recordings.
type Options struct {
	Rich        bool
	Interactive bool
	Dark        bool
	Width       int
	Profile     colorprofile.Profile
}

// New detects what out can show. in is the stream prompts would read; nil
// means os.Stdin.
func New(out io.Writer, in io.Reader) *Term {
	if in == nil {
		in = os.Stdin
	}
	outTTY := isTerminal(out)
	cw := colorprofile.NewWriter(out, os.Environ())
	t := &Term{
		W:           cw,
		Rich:        outTTY,
		Interactive: outTTY && isTerminal(in),
		Width:       DefaultWidth,
		Profile:     cw.Profile,
		Dark:        true,
	}
	if f, ok := out.(*os.File); ok && outTTY {
		if w, _, err := term.GetSize(f.Fd()); err == nil && w > 0 {
			t.Width = min(w, maxWidth)
		}
		t.Dark = detectDark(in, f)
	}
	t.Theme = NewTheme(t.Dark)
	return t
}

// NewWith builds a Term with no detection at all.
func NewWith(out io.Writer, o Options) *Term {
	w := o.Width
	if w <= 0 {
		w = DefaultWidth
	}
	return &Term{
		W:           &colorprofile.Writer{Forward: out, Profile: o.Profile},
		Rich:        o.Rich,
		Interactive: o.Interactive,
		Dark:        o.Dark,
		Width:       w,
		Theme:       NewTheme(o.Dark),
		Profile:     o.Profile,
	}
}

// Plain is a Term for a writer that is never a terminal: the old output.
func Plain(out io.Writer) *Term {
	return NewWith(out, Options{Profile: colorprofile.NoTTY})
}

// detectDark asks the terminal for its background. KUMOSS_THEME=light|dark
// overrides it, for a terminal that does not answer the query.
func detectDark(in io.Reader, out *os.File) bool {
	if dark, ok := ThemeOverride(); ok {
		return dark
	}
	if f, ok := in.(*os.File); ok && isTerminal(f) {
		return lipgloss.HasDarkBackground(f, out)
	}
	return true
}

// ThemeOverride is the background KUMOSS_THEME names, and whether it names
// one. It beats every detection: a terminal can misreport its background.
func ThemeOverride() (dark, ok bool) {
	switch strings.ToLower(os.Getenv("KUMOSS_THEME")) {
	case "light":
		return false, true
	case "dark":
		return true, true
	}
	return false, false
}

// isTerminal is true for an *os.File that is a terminal. Anything else — a
// buffer, a pipe wrapped in a writer — is not.
func isTerminal(v any) bool {
	f, ok := v.(interface{ Fd() uintptr })
	return ok && term.IsTerminal(f.Fd())
}

// Print writes s through the colour-aware writer.
func (t *Term) Print(s string) {
	_, _ = io.WriteString(t.W, s)
}

// Println writes s and a newline through the colour-aware writer.
func (t *Term) Println(s string) {
	_, _ = io.WriteString(t.W, s+"\n")
}
