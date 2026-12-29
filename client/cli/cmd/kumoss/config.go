// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package cmd

import (
	"bufio"
	"strings"

	"charm.land/lipgloss/v2"
	"github.com/InditexTech/kumoss/client/cli/internal/cli"
	"github.com/InditexTech/kumoss/client/cli/internal/pipeline"
	"github.com/InditexTech/kumoss/client/cli/internal/tui"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
	"github.com/spf13/cobra"
)

func NewConfigCmd(root *cobra.Command, flags *cli.Flags) *cobra.Command {
	cmd := &cobra.Command{
		Use:   "config <section>",
		Short: "Reopen one wizard section and apply it",
		Long: "Reopen one wizard section, prefilled from the current files.\n\n" +
			"Sections: llm, git, cloud, engine, storage, notifications, secrets.\n\n" +
			"It shows a diff of the generated files with the secrets masked and,\n" +
			"on confirmation, writes them and recreates only the containers that\n" +
			"read them: llm and git recreate core; cloud and engine recreate iac;\n" +
			"storage recreates core, iac and object-storage; notifications recreates\n" +
			"core and notifications; secrets rotates a token pair. `docker compose\n" +
			"restart` would keep the old environment, so the containers are\n" +
			"recreated.\n\n" +
			"With no section it lists them.",
		Args: cobra.MaximumNArgs(1),
		ValidArgsFunction: func(*cobra.Command, []string, string) ([]string, cobra.ShellCompDirective) {
			names := make([]string, 0, len(pipeline.Sections))
			for _, s := range pipeline.Sections {
				names = append(names, s.Name)
			}
			return names, cobra.ShellCompDirectiveNoFileComp
		},
		RunE: func(cmd *cobra.Command, args []string) error {
			t := ui.New(cmd.OutOrStdout(), cmd.InOrStdin())
			if len(args) == 0 {
				t.Print(renderSections(t))
				return nil
			}
			in := bufio.NewReader(cmd.InOrStdin())
			return pipeline.RunConfig(cmd.Context(), pipeline.ConfigOptions{
				Home:    flags.Home,
				Section: args[0],
				UI: &tui.Wizard{
					In:  in,
					Out: cmd.OutOrStdout(),
				},
				Confirm: func(diff string) (bool, error) {
					t.Print(t.Diff(diff))
					t.Println("")
					return t.Confirm(in, "Write these changes and recreate the containers?",
						"Only the containers that read a changed file are recreated.",
						"Write and recreate", "Cancel")
				},
				Verbose: flags.Verbose,
				Out:     cmd.OutOrStdout(),
				Warn:    cmd.ErrOrStderr(),
			})
		},
	}
	root.AddCommand(cmd)
	return cmd
}

// renderSections lists the sections and the containers each one recreates.
// Plain output keeps the "<name> recreates [..]" lines.
func renderSections(t *ui.Term) string {
	if !t.Rich {
		var b strings.Builder
		for _, s := range pipeline.Sections {
			b.WriteString(padRight(s.Name, 14) + " recreates " + "[" + strings.Join(s.Services, " ") + "]\n")
		}
		return b.String()
	}
	rows := make([][]string, 0, len(pipeline.Sections))
	for _, s := range pipeline.Sections {
		rows = append(rows, []string{s.Name, strings.Join(s.Services, ", ")})
	}
	th := t.Theme
	return t.Table([]string{"Section", "Recreates"}, rows, func(_, col int, _ string) lipgloss.Style {
		if col == 0 {
			return th.Code
		}
		return th.Muted
	}) + t.Hint("", "edit one with", "kumoss config <section>")
}

func padRight(s string, n int) string {
	if len(s) >= n {
		return s
	}
	return s + strings.Repeat(" ", n-len(s))
}
