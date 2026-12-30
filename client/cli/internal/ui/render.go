// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package ui

import (
	"fmt"
	"image/color"
	"path/filepath"
	"strings"
	"text/tabwriter"

	"charm.land/glamour/v2"
	"charm.land/glamour/v2/ansi"
	"charm.land/glamour/v2/styles"
	"charm.land/lipgloss/v2"
	"charm.land/lipgloss/v2/table"
	"charm.land/lipgloss/v2/tree"
)

// Banner is the one-line header at the top of a report: the product, the CLI
// version and the stack tag it targets. Plain output keeps the old line.
func (t *Term) Banner(version, stack string) string {
	if !t.Rich {
		return fmt.Sprintf("Kumoss %s (stack %s)\n", version, stack)
	}
	th := t.Theme
	return th.Title.Render("◆ kumoss") + " " +
		th.Badge.Render(version) + " " +
		th.Muted.Render("stack ") + th.Code.Render(stack) + "\n"
}

// Heading is a section title inside a report, with a faint rule after it.
func (t *Term) Heading(title string) string {
	if !t.Rich {
		return title + "\n"
	}
	th := t.Theme
	rule := max(0, min(t.Width, 60)-lipgloss.Width(title)-1)
	return th.Heading.Render(title) + " " + th.Faint.Render(strings.Repeat("─", rule)) + "\n"
}

// Table lays out rows under headers. style colours one cell, by row and column
// of the data (headers excluded); nil keeps the text colour. Plain output is
// the tab-aligned columns the CLI always printed, upper-case headers included.
func (t *Term) Table(headers []string, rows [][]string, style func(row, col int, cell string) lipgloss.Style) string {
	if !t.Rich {
		var b strings.Builder
		tw := tabwriter.NewWriter(&b, 0, 0, 2, ' ', 0)
		if len(headers) > 0 {
			fmt.Fprintln(tw, strings.ToUpper(strings.Join(headers, "\t")))
		}
		for _, r := range rows {
			fmt.Fprintln(tw, strings.Join(r, "\t"))
		}
		_ = tw.Flush()
		return b.String()
	}
	th := t.Theme
	tb := table.New().
		Border(lipgloss.RoundedBorder()).
		BorderStyle(lipgloss.NewStyle().Foreground(th.P.Border)).
		Headers(headers...).
		Rows(rows...).
		StyleFunc(func(row, col int) lipgloss.Style {
			base := lipgloss.NewStyle().Padding(0, 1)
			if row == table.HeaderRow {
				return base.Foreground(th.P.Primary).Bold(true)
			}
			if style != nil && row >= 0 && row < len(rows) && col < len(rows[row]) {
				return style(row, col, rows[row][col]).Padding(0, 1)
			}
			return base.Foreground(th.P.Text)
		})
	return tb.Render() + "\n"
}

// Check is one pass/fail line: a symbol, a label and a detail. Plain output is
// the "ok  "/"FAIL" column doctor always printed.
func (t *Term) Check(ok bool, label, detail string) string {
	if !t.Rich {
		mark := "ok  "
		if !ok {
			mark = "FAIL"
		}
		return fmt.Sprintf("%-4s %-16s %s\n", mark, label, detail)
	}
	th := t.Theme
	sym, st := th.OK.Render(SymOK), th.Text
	if !ok {
		sym, st = th.Err.Render(SymFail), th.Err
	}
	return fmt.Sprintf("%s %s %s\n", sym, st.Width(16).Render(label), th.Muted.Render(detail))
}

// Note is a line with a symbol and a colour by kind: "ok", "warn", "err" or
// "info". Plain output prints prefix and text, the old "skipped: …" lines.
func (t *Term) Note(kind, prefix, text string) string {
	if !t.Rich {
		if prefix == "" {
			return text + "\n"
		}
		return prefix + ": " + text + "\n"
	}
	th := t.Theme
	sym := th.Accent.Render(SymArrow)
	switch kind {
	case "ok":
		sym = th.OK.Render(SymOK)
	case "warn":
		sym = th.Warn.Render(SymWarn)
	case "err":
		sym = th.Err.Render(SymFail)
	case "skip":
		sym = th.Faint.Render(SymSkip)
	}
	if prefix != "" {
		return fmt.Sprintf("%s %s %s\n", sym, th.Muted.Render(prefix), th.Text.Render(text))
	}
	return fmt.Sprintf("%s %s\n", sym, th.Text.Render(text))
}

// Hint is a callout naming a command to run. Plain output keeps the given
// plain line verbatim, so each caller decides its own wording there.
func (t *Term) Hint(plain, label, command string) string {
	if !t.Rich {
		return plain + "\n"
	}
	th := t.Theme
	return th.Callout.Render(th.Muted.Render(label)+" "+th.Code.Render(command)) + "\n"
}

// KV lays out label/value pairs with the labels aligned.
func (t *Term) KV(pairs [][2]string) string {
	w := 0
	for _, p := range pairs {
		w = max(w, lipgloss.Width(p[0]))
	}
	var b strings.Builder
	for _, p := range pairs {
		if !t.Rich {
			fmt.Fprintf(&b, "  %-*s %s\n", w, p[0], p[1])
			continue
		}
		b.WriteString("  " + t.Theme.Key.Width(w+1).Render(p[0]) + " " + t.Theme.Value.Render(p[1]) + "\n")
	}
	return b.String()
}

// Diff colours a masked file diff: "+ " lines green, "- " lines red, a file
// header bold, an "unchanged" line faint. The text is the one diffReport built.
func (t *Term) Diff(diff string) string {
	if !t.Rich {
		return diff
	}
	th := t.Theme
	var b strings.Builder
	for line := range strings.SplitSeq(strings.TrimRight(diff, "\n"), "\n") {
		switch {
		case strings.HasPrefix(line, "+ "):
			b.WriteString(th.OK.Render("  "+line) + "\n")
		case strings.HasPrefix(line, "- "):
			b.WriteString(th.Err.Render("  "+line) + "\n")
		case strings.HasSuffix(line, ": unchanged"):
			b.WriteString(th.Faint.Render(SymSkip+" "+line) + "\n")
		case strings.HasPrefix(line, "Recreate: "):
			b.WriteString(th.Muted.Render("Recreate ") + th.Code.Render(strings.TrimPrefix(line, "Recreate: ")) + "\n")
		case strings.HasSuffix(line, ":"):
			b.WriteString(th.Heading.Render(SymArrow+" "+line) + "\n")
		default:
			b.WriteString(line + "\n")
		}
	}
	return b.String()
}

// Tree renders a titled tree. Plain output is an indented list.
func (t *Term) Tree(root string, children ...any) string {
	tr := tree.Root(root).Child(children...)
	if t.Rich {
		th := t.Theme
		tr = tr.RootStyle(th.Title).
			EnumeratorStyle(th.Faint).
			IndenterStyle(th.Faint).
			ItemStyle(th.Text)
	}
	return tr.String() + "\n"
}

// Markdown renders md with glamour, in the palette's colours. Plain output
// returns md unchanged: it is already readable text.
func (t *Term) Markdown(md string) string {
	if !t.Rich {
		return md
	}
	r, err := glamour.NewTermRenderer(
		glamour.WithStyles(t.glamourStyle()),
		glamour.WithWordWrap(min(t.Width, 100)-4),
	)
	if err != nil {
		return md
	}
	out, err := r.Render(md)
	if err != nil {
		return md
	}
	return out
}

// glamourStyle is glamour's own dark or light style with the brand colours on
// the elements that carry meaning: headings, code, links and list markers.
func (t *Term) glamourStyle() ansi.StyleConfig {
	s := styles.LightStyleConfig
	if t.Dark {
		s = styles.DarkStyleConfig
	}
	p := t.Theme.P
	primary, secondary, muted := hex(p.Primary), hex(p.Secondary), hex(p.Muted)
	s.Document.Margin = uintPtr(1)
	s.H1.Color, s.H1.BackgroundColor = strPtr(hex(p.OnAccent)), strPtr(primary)
	s.H2.Color, s.H3.Color, s.H4.Color = &primary, &primary, &primary
	s.Heading.Color = &primary
	s.H2.Prefix, s.H3.Prefix, s.H4.Prefix = "", "", ""
	s.Code.Color, s.Code.BackgroundColor = &secondary, nil
	s.Link.Color, s.LinkText.Color = &secondary, &secondary
	s.Item.BlockPrefix = SymBullet + " "
	s.Enumeration.Color = &primary
	s.BlockQuote.Color = &muted
	return s
}

func hex(c color.Color) string {
	r, g, b, _ := c.RGBA()
	return fmt.Sprintf("#%02X%02X%02X", r>>8, g>>8, b>>8)
}

func strPtr(s string) *string { return &s }
func uintPtr(u uint) *uint    { return &u }

// File is one entry of FileTree: a path relative to the tree's root, and a
// short note such as "0600" or "new".
type File struct {
	Rel  string
	Note string
}

// FileTree renders files as a directory tree under root. Plain output lists
// one path per line.
func (t *Term) FileTree(root string, files []File) string {
	if !t.Rich {
		var b strings.Builder
		for _, f := range files {
			b.WriteString("  " + filepath.Join(root, f.Rel))
			if f.Note != "" {
				b.WriteString(" (" + f.Note + ")")
			}
			b.WriteString("\n")
		}
		return b.String()
	}
	th := t.Theme
	top := tree.Root(root)
	dirs := map[string]*tree.Tree{"": top}
	var dirOf func(dir string) *tree.Tree
	dirOf = func(dir string) *tree.Tree {
		if d, ok := dirs[dir]; ok {
			return d
		}
		parent, name := filepath.Split(dir)
		d := tree.Root(th.Accent.Render(name + "/"))
		dirOf(strings.TrimSuffix(parent, "/")).Child(d)
		dirs[dir] = d
		return d
	}
	for _, f := range files {
		dir, name := filepath.Split(f.Rel)
		label := th.Text.Render(name)
		if f.Note != "" {
			label += " " + th.Faint.Render(f.Note)
		}
		dirOf(strings.TrimSuffix(dir, "/")).Child(label)
	}
	top = top.RootStyle(th.Title).EnumeratorStyle(th.Faint).IndenterStyle(th.Faint)
	return top.String() + "\n"
}
