// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package dashboard

import (
	"fmt"
	"image/color"
	"io"
	"strconv"
	"strings"

	"charm.land/lipgloss/v2"
	"charm.land/lipgloss/v2/table"

	"github.com/InditexTech/kumoss/client/cli/internal/pipeline"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
)

// term is a rich Term over the dashboard's theme, so the views reuse the
// CLI's renderers instead of drawing their own.
func (m *Model) term() *ui.Term {
	t := ui.NewWith(io.Discard, ui.Options{Rich: true, Width: m.bodyWidth()})
	t.Theme = m.th
	return t
}

func (m *Model) viewStatus() string {
	th := m.th
	if m.status == nil {
		if m.statusErr != nil {
			return th.Err.Render(ui.SymFail+" "+m.statusErr.Error()) + "\n\n" +
				th.Muted.Render("Is docker running? ") + th.Code.Render("kumoss doctor") + th.Muted.Render(" checks.")
		}
		return m.spin.View() + " " + th.Muted.Render("Asking docker compose…")
	}
	if m.notInstalled {
		return th.Heading.Render("Kumoss is not installed in "+m.b.Home()+" yet.") + "\n\n" +
			th.Muted.Render("Press ") + th.Code.Render("i") + th.Muted.Render(" to run the init wizard. It asks a few questions, writes the") + "\n" +
			th.Muted.Render("configuration, and offers to start the stack.")
	}
	if len(m.status.Services) == 0 {
		return th.Heading.Render("No containers yet.") + "\n\n" +
			th.Muted.Render("Press ") + th.Code.Render("u") + th.Muted.Render(" to start the stack, or ") +
			th.Code.Render("i") + th.Muted.Render(" to run the init wizard.")
	}

	var b strings.Builder
	b.WriteString(m.servicesTable())
	b.WriteString("\n")

	// The probes and the notes share the space under the table.
	t := m.term()
	var side strings.Builder
	side.WriteString(th.Heading.Render("Health probes") + "\n")
	for _, p := range m.status.Probes {
		sym := th.OK.Render(ui.SymOK)
		if !p.OK {
			sym = th.Err.Render(ui.SymFail)
		}
		side.WriteString(sym + " " + th.Code.Render(p.Service) + " " + th.Faint.Render(p.URL) + "\n")
	}
	for _, line := range m.status.PendingRecreate {
		side.WriteString(t.Note("warn", "pending recreate", line))
	}
	for _, line := range m.status.Skipped {
		side.WriteString(t.Note("skip", "skipped", line))
	}
	if m.statusErr != nil {
		side.WriteString(th.Err.Render(ui.SymFail+" last refresh failed: "+firstLine(m.statusErr.Error())) + "\n")
	}
	b.WriteString(side.String())
	return b.String()
}

// tableChrome is the lines a table adds around its rows: the top border, the
// header, the rule under it and the bottom border.
const tableChrome = 4

// servicesTable is the status table with the cursor row highlighted. When
// the stack has more services than the body has rows, it shows the window
// that holds the cursor, and says which rows those are.
func (m *Model) servicesTable() string {
	th := m.th
	all := m.status.Services
	services, off := all, 0
	if fit := m.bodyH - tableChrome - 1; m.bodyH > 0 && len(all) > fit {
		fit = max(1, fit)
		if m.selected >= fit {
			off = m.selected - fit + 1
		}
		services = all[off:min(len(all), off+fit)]
	}
	selected := m.selected - off
	rows := make([][]string, 0, len(services))
	for i, s := range services {
		cursor := "  "
		if i == selected {
			cursor = ui.SymArrow + " "
		}
		health := s.Health
		if health == "" {
			health = "–"
		}
		rows = append(rows, []string{cursor + s.Service, s.State, health, s.Uptime, strconv.Itoa(s.Restarts)})
	}
	out := table.New().
		Border(lipgloss.RoundedBorder()).
		BorderStyle(lipgloss.NewStyle().Foreground(th.P.Border)).
		BorderColumn(false).
		Headers("  Service", "State", "Health", "Uptime", "Restarts").
		Rows(rows...).
		Width(min(m.bodyWidth(), 100)).
		StyleFunc(func(row, col int) lipgloss.Style {
			base := lipgloss.NewStyle().Padding(0, 1)
			if row == table.HeaderRow {
				return base.Foreground(th.P.Primary).Bold(true)
			}
			s := services[row]
			if row == selected {
				base = base.Background(th.P.Surface)
			}
			switch col {
			case 0:
				if row == selected {
					return base.Foreground(th.P.Primary).Bold(true)
				}
				return base.Foreground(th.P.Secondary)
			case 1:
				return base.Foreground(stateColor(th, s.State))
			case 2:
				if s.Health == "" {
					return base.Foreground(th.P.Faint)
				}
				return base.Foreground(stateColor(th, s.Health))
			case 4:
				if s.Restarts > 0 {
					return base.Foreground(th.P.Warn)
				}
				return base.Foreground(th.P.Muted)
			}
			return base.Foreground(th.P.Text)
		}).Render()
	if len(services) < len(all) {
		out += "\n" + th.Faint.Render(fmt.Sprintf("rows %d–%d of %d; ↑/↓ scroll", off+1, off+len(services), len(all)))
	}
	return out + "\n"
}

func stateColor(th *ui.Theme, word string) color.Color {
	return th.State(word).GetForeground()
}

func (m *Model) viewDoctor() string {
	th := m.th
	if m.doctor == nil {
		if m.doctorErr != nil {
			return th.Err.Render(ui.SymFail + " " + m.doctorErr.Error())
		}
		return m.spin.View() + " " + th.Muted.Render("Checking docker and the generated files…")
	}
	out := pipeline.RenderDoctorChecks(m.term(), m.doctor)
	if m.doctor.Failed == 0 {
		out += "\n" + th.OK.Render(ui.SymOK+" Every check passed.") + "\n"
	} else {
		out += "\n" + th.Err.Render(fmt.Sprintf("%s %d failed.", ui.SymFail, m.doctor.Failed)) + "\n"
	}
	lines := strings.Split(out, "\n")
	m.doctorScroll = min(m.doctorScroll, max(0, len(lines)-m.bodyH))
	return strings.Join(lines[m.doctorScroll:], "\n")
}

func (m *Model) viewConfig() string {
	th := m.th
	var b strings.Builder
	b.WriteString(th.Heading.Render("Reconfigure one section") + "\n")
	b.WriteString(th.Muted.Render("Enter opens the section's forms prefilled; the diff is shown before anything is written.") + "\n\n")
	for i, s := range m.b.Sections() {
		name := th.Code.Width(16).Render(s.Name)
		prefix := "  "
		if i == m.cfgSel {
			prefix = th.Title.Render(ui.SymArrow + " ")
			name = th.Badge.Width(16).Render(s.Name)
		}
		b.WriteString(prefix + name + " " + th.Muted.Render("recreates "+strings.Join(s.Services, ", ")) + "\n")
	}
	b.WriteString("\n" + th.Muted.Render("Or press ") + th.Code.Render("i") +
		th.Muted.Render(" for the whole init wizard, with the review screen before writing.") + "\n")
	return b.String()
}
