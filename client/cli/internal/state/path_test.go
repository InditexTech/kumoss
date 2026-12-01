// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package state

import (
	"os"
	"path/filepath"
	"testing"
)

// A compose volume source gets no shell, so the ~ and the $HOME a user types
// into the wizard have to be resolved before they reach the file.
func TestHostPathResolvesTheShellsShorthands(t *testing.T) {
	home, err := os.UserHomeDir()
	if err != nil {
		t.Skip("no home directory")
	}
	want := filepath.Join(home, ".config/gcloud/adc.json")
	for _, in := range []string{
		"~/.config/gcloud/adc.json",
		"$HOME/.config/gcloud/adc.json",
		"${HOME}/.config/gcloud/adc.json",
		"  ~/.config/gcloud/adc.json  ",
		want,
	} {
		if got := HostPath(in); got != want {
			t.Errorf("HostPath(%q) = %q, want %q", in, got, want)
		}
	}
}

// A relative path means the directory the user is in, not src/, where compose
// would resolve it. Empty stays empty: the callers read that as "no file".
func TestHostPathAbsolutizesAndKeepsEmpty(t *testing.T) {
	cwd, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	if got, want := HostPath("sa.json"), filepath.Join(cwd, "sa.json"); got != want {
		t.Errorf("HostPath(relative) = %q, want %q", got, want)
	}
	for _, blank := range []string{"", "   "} {
		if got := HostPath(blank); got != "" {
			t.Errorf("HostPath(%q) = %q, want empty", blank, got)
		}
	}
}
