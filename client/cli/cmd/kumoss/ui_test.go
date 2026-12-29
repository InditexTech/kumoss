// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package cmd

import (
	"bytes"
	"errors"
	"strings"
	"testing"

	"github.com/InditexTech/kumoss/client/cli/internal/cli"
	"github.com/spf13/cobra"
)

func uiRoot(out *bytes.Buffer) *cobra.Command {
	var flags cli.Flags
	root := &cobra.Command{Use: "kumoss", SilenceUsage: true, SilenceErrors: true}
	NewUICmd(root, &flags)
	NewConfigCmd(root, &flags)
	root.SetOut(out)
	root.SetErr(out)
	root.SetIn(strings.NewReader(""))
	return root
}

// Bare kumoss off a terminal is the help, as it always was: a script that
// runs it must not hang on a full-screen view.
func TestBareKumossPrintsHelpOffATerminal(t *testing.T) {
	var out bytes.Buffer
	root := uiRoot(&out)
	root.SetArgs(nil)
	if err := root.Execute(); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(out.String(), "Usage:") {
		t.Errorf("no help printed:\n%s", out.String())
	}
}

// kumoss ui asks for the dashboard by name, so off a terminal it says why
// it cannot open one.
func TestUIRefusesOffATerminal(t *testing.T) {
	var out bytes.Buffer
	root := uiRoot(&out)
	root.SetArgs([]string{"ui"})
	if err := root.Execute(); !errors.Is(err, errNotATerminal) {
		t.Errorf("err = %v, want errNotATerminal", err)
	}
}

// The plain section list keeps its old lines.
func TestConfigListsTheSectionsPlain(t *testing.T) {
	var out bytes.Buffer
	root := uiRoot(&out)
	root.SetArgs([]string{"config"})
	if err := root.Execute(); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(out.String(), "llm            recreates [core]\n") {
		t.Errorf("listing changed:\n%s", out.String())
	}
}
