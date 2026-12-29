// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package dashboard

import "charm.land/bubbles/v2/key"

// keyMap is every binding. Each tab shows the ones it acts on, so the help
// line never advertises a key that does nothing where it is read.
type keyMap struct {
	Tab, PrevTab, Quit, Help, Refresh key.Binding

	Up, Down, Logs                 key.Binding
	Start, Stop, Restart, Recreate key.Binding
	StackUp, StackDown, Init       key.Binding

	Follow, Search, NextService, PrevService, Top, Bottom key.Binding

	Edit key.Binding
}

func newKeyMap() keyMap {
	b := func(keys []string, k, help string) key.Binding {
		return key.NewBinding(key.WithKeys(keys...), key.WithHelp(k, help))
	}
	return keyMap{
		Tab:     b([]string{"tab"}, "tab", "next tab"),
		PrevTab: b([]string{"shift+tab"}, "⇧tab", "previous tab"),
		Quit:    b([]string{"q", "ctrl+c"}, "q", "quit"),
		Help:    b([]string{"?"}, "?", "more keys"),
		Refresh: b([]string{"g", "ctrl+r"}, "g", "refresh"),

		Up:   b([]string{"up", "k"}, "↑/k", "up"),
		Down: b([]string{"down", "j"}, "↓/j", "down"),
		Logs: b([]string{"enter", "l"}, "enter", "logs"),

		Start:    b([]string{"s"}, "s", "start"),
		Stop:     b([]string{"x"}, "x", "stop"),
		Restart:  b([]string{"r"}, "r", "restart"),
		Recreate: b([]string{"R"}, "R", "recreate"),

		StackUp:   b([]string{"u"}, "u", "stack up"),
		StackDown: b([]string{"D"}, "D", "stack down"),
		Init:      b([]string{"i"}, "i", "init wizard"),

		Follow:      b([]string{"f"}, "f", "follow"),
		Search:      b([]string{"/"}, "/", "filter"),
		NextService: b([]string{"]", "right"}, "]", "next service"),
		PrevService: b([]string{"[", "left"}, "[", "prev service"),
		Top:         b([]string{"home"}, "home", "top"),
		Bottom:      b([]string{"end", "G"}, "G", "bottom"),

		Edit: b([]string{"enter"}, "enter", "edit section"),
	}
}

// helpFor adapts the bindings of one tab to bubbles/help.
type helpFor struct {
	short []key.Binding
	full  [][]key.Binding
}

func (h helpFor) ShortHelp() []key.Binding  { return h.short }
func (h helpFor) FullHelp() [][]key.Binding { return h.full }

func (m *Model) help() helpFor {
	k := m.keys
	global := []key.Binding{k.Tab, k.Refresh, k.Help, k.Quit}
	switch m.tab {
	case tabStatus:
		return helpFor{
			short: []key.Binding{k.Up, k.Down, k.Logs, k.Restart, k.Stop, k.Start, k.Help, k.Quit},
			full: [][]key.Binding{
				{k.Up, k.Down, k.Logs},
				{k.Start, k.Stop, k.Restart, k.Recreate},
				{k.StackUp, k.StackDown, k.Init},
				global,
			},
		}
	case tabLogs:
		return helpFor{
			short: []key.Binding{k.PrevService, k.NextService, k.Follow, k.Search, k.Help, k.Quit},
			full: [][]key.Binding{
				{k.Up, k.Down, k.Top, k.Bottom},
				{k.PrevService, k.NextService, k.Follow, k.Search},
				global,
			},
		}
	case tabDoctor:
		return helpFor{
			short: []key.Binding{k.Refresh, k.Up, k.Down, k.Tab, k.Quit},
			full:  [][]key.Binding{{k.Up, k.Down}, global},
		}
	default:
		return helpFor{
			short: []key.Binding{k.Up, k.Down, k.Edit, k.Init, k.Tab, k.Quit},
			full:  [][]key.Binding{{k.Up, k.Down, k.Edit, k.Init}, global},
		}
	}
}
