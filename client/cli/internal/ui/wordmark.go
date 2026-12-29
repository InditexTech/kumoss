// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package ui

import (
	"strings"

	"charm.land/lipgloss/v2"
)

// wordmark is KUMOSS in block letters with a drop shadow: the full blocks are
// the letters, the box-drawing runes their shadow.
var wordmark = []string{
	"██╗  ██╗██╗   ██╗███╗   ███╗ ██████╗ ███████╗███████╗",
	"██║ ██╔╝██║   ██║████╗ ████║██╔═══██╗██╔════╝██╔════╝",
	"█████╔╝ ██║   ██║██╔████╔██║██║   ██║███████╗███████╗",
	"██╔═██╗ ██║   ██║██║╚██╔╝██║██║   ██║╚════██║╚════██║",
	"██║  ██╗╚██████╔╝██║ ╚═╝ ██║╚██████╔╝███████║███████║",
	"╚═╝  ╚═╝ ╚═════╝ ╚═╝     ╚═╝ ╚═════╝ ╚══════╝╚══════╝",
}

// wordmarkWidth is the widest line of the wordmark, in cells.
var wordmarkWidth = lipgloss.Width(wordmark[0])

// Wordmark is the KUMOSS logo for the screens that open a session: the root
// help, init and version. The letters blend from the primary to the secondary
// colour across the word, over a faint shadow, with tagline under them. A
// terminal too narrow for the logo gets the one-line mark instead; anything
// that is not a terminal gets nothing, so piped output is unchanged.
func (t *Term) Wordmark(tagline string) string {
	if !t.Rich {
		return ""
	}
	th := t.Theme
	if t.Width < wordmarkWidth {
		line := th.Title.Render("◆ kumoss")
		if tagline != "" {
			line += "  " + th.Muted.Render(tagline)
		}
		return line + "\n"
	}

	ramp := lipgloss.Blend1D(wordmarkWidth, th.P.Primary, th.P.Secondary)
	shadow := lipgloss.NewStyle().Foreground(th.P.Faint)
	var b strings.Builder
	for _, line := range wordmark {
		for i, r := range []rune(line) {
			switch {
			case r == ' ':
				b.WriteRune(r)
			case r == '█':
				b.WriteString(lipgloss.NewStyle().Foreground(ramp[i]).Render(string(r)))
			default:
				b.WriteString(shadow.Render(string(r)))
			}
		}
		b.WriteByte('\n')
	}
	if tagline != "" {
		b.WriteString(th.Muted.Render(tagline) + "\n")
	}
	return b.String()
}
