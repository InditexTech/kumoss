// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package ui

import (
	"image/color"
	"io"
	"os"
	"strings"
	"time"

	"charm.land/lipgloss/v2"
	"charm.land/log/v2"
)

// Log is the CLI's diagnostic logger, on stderr so it never mixes with a
// report a script reads from stdout. Quiet by default: --debug lowers it to
// show every docker command the CLI runs.
var Log = newLogger(os.Stderr)

func newLogger(w io.Writer) *log.Logger {
	l := log.NewWithOptions(w, log.Options{
		Level:      log.WarnLevel,
		TimeFormat: time.TimeOnly,
	})
	l.SetStyles(logStyles(NewPalette(true)))
	return l
}

// SetDebug switches the debug output on.
func SetDebug(on bool) {
	if on {
		Log.SetLevel(log.DebugLevel)
		Log.SetReportTimestamp(true)
	}
}

// QuietLog sends the log to w until the returned func restores stderr. The
// dashboard owns the whole screen, so a debug line written under it would
// tear the frame.
func QuietLog(w io.Writer) (restore func()) {
	Log.SetOutput(w)
	return func() { Log.SetOutput(os.Stderr) }
}

// Debugging reports whether --debug is on.
func Debugging() bool { return Log.GetLevel() <= log.DebugLevel }

func logStyles(p Palette) *log.Styles {
	s := log.DefaultStyles()
	level := func(l log.Level, c color.Color) lipgloss.Style {
		return lipgloss.NewStyle().SetString(strings.ToUpper(l.String())).Bold(true).Width(5).Foreground(c)
	}
	s.Levels[log.DebugLevel] = level(log.DebugLevel, p.Primary)
	s.Levels[log.InfoLevel] = level(log.InfoLevel, p.Secondary)
	s.Levels[log.WarnLevel] = level(log.WarnLevel, p.Warn)
	s.Levels[log.ErrorLevel] = level(log.ErrorLevel, p.Err)
	s.Key = lipgloss.NewStyle().Foreground(p.Muted)
	s.Timestamp = lipgloss.NewStyle().Foreground(p.Faint)
	return s
}

// Warn prints a non-fatal warning to w. A terminal gets the logger's styled
// WARN line; anything else the plain "warning: …" line the CLI always wrote.
func Warn(w io.Writer, msg string) {
	if w == nil {
		return
	}
	if !isTerminal(w) {
		_, _ = io.WriteString(w, "warning: "+msg+"\n")
		return
	}
	l := log.NewWithOptions(w, log.Options{Level: log.WarnLevel})
	l.SetStyles(logStyles(NewPalette(true)))
	l.Warn(msg)
}
