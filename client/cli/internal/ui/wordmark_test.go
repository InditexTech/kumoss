// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package ui

import (
	"bytes"
	"strings"
	"testing"

	"github.com/charmbracelet/colorprofile"
	"github.com/charmbracelet/x/ansi"
)

// The logo is for terminals only: a pipe gets nothing, a narrow terminal the
// one-line mark, a wide one the block letters with the tagline under them.
func TestWordmarkFitsWhereItIsShown(t *testing.T) {
	if got := Plain(&bytes.Buffer{}).Wordmark("tag"); got != "" {
		t.Errorf("plain output got a logo: %q", got)
	}

	narrow := NewWith(&bytes.Buffer{}, Options{Rich: true, Dark: true, Width: 40, Profile: colorprofile.TrueColor})
	if got := ansi.Strip(narrow.Wordmark("tag")); got != "◆ kumoss  tag\n" {
		t.Errorf("narrow terminal: got %q", got)
	}

	wide := NewWith(&bytes.Buffer{}, Options{Rich: true, Dark: true, Width: 80, Profile: colorprofile.TrueColor})
	got := ansi.Strip(wide.Wordmark("tag"))
	if want := strings.Join(wordmark, "\n") + "\ntag\n"; got != want {
		t.Errorf("wide terminal:\n%s\nwant:\n%s", got, want)
	}
	for _, line := range wordmark {
		if w := ansi.StringWidth(line); w != wordmarkWidth {
			t.Errorf("wordmark line is %d cells, want %d: %q", w, wordmarkWidth, line)
		}
	}
}
