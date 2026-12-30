// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package cmd

import (
	"fmt"
	"os"
	"path/filepath"

	"github.com/InditexTech/kumoss/client/cli/internal/cli"
	"github.com/InditexTech/kumoss/client/cli/internal/home"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
	"github.com/spf13/cobra"
)

func NewHomeCmd(root *cobra.Command, flags *cli.Flags) *cobra.Command {
	cmd := &cobra.Command{
		Use:   "home",
		Short: "Print the resolved Kumoss home directory",
		Long: "Print the resolved Kumoss home directory.\n\n" +
			"The path is taken from the first of: KUMOSS_HOME, the pointer file\n" +
			"written by a previous choice, then ~/.kumoss. Uninstall clears the\n" +
			"pointer itself, so there is no --reset to run.",
		RunE: func(cmd *cobra.Command, _ []string) error {
			// Only an explicitly chosen home is worth remembering. HomeOverride
			// stays in the code for when --home is registered again.
			if flags.HomeOverride != "" {
				if err := home.SetPointer(flags.Home.Root); err != nil {
					return err
				}
				return printHome(cmd, flags.Home, "Kumoss home persisted to")
			}
			return printHome(cmd, flags.Home, "Kumoss home is set to")
		},
	}
	root.AddCommand(cmd)
	return cmd
}

func printHome(cmd *cobra.Command, h home.Home, msg string) error {
	t := ui.New(cmd.OutOrStdout(), nil)
	if !t.Rich {
		_, err := fmt.Fprintf(cmd.OutOrStdout(), "%s: %s\n", msg, h.Root)
		return err
	}
	t.Println(t.Theme.Muted.Render(msg+":") + " " + t.Theme.Code.Render(h.Root))
	if files := homeLayout(h); len(files) > 0 {
		t.Println("")
		t.Print(t.FileTree(h.Root, files))
	}
	return nil
}

// homeLayout is what the home holds today, from the files init writes: an
// empty list for a home that was never installed.
func homeLayout(h home.Home) []ui.File {
	var files []ui.File
	for _, f := range []struct{ path, note string }{
		{h.StateFile(), "your answers"},
		{h.ComposeOverride(), "generated"},
		{h.ConfigYAML(), "mounted into core"},
		{h.ComposeFile(), "at the release tag"},
		{h.CoreEnv(), "secrets"},
		{h.ServiceEnv("iac"), "secrets"},
		{h.ServiceEnv("notifications"), "secrets"},
	} {
		if _, err := os.Stat(f.path); err != nil {
			continue
		}
		if rel, err := filepath.Rel(h.Root, f.path); err == nil {
			files = append(files, ui.File{Rel: rel, Note: f.note})
		}
	}
	return files
}
