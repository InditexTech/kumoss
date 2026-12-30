// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package cmd

import (
	"errors"

	"github.com/InditexTech/kumoss/client/cli/internal/cli"
	"github.com/InditexTech/kumoss/client/cli/internal/dashboard"
	"github.com/InditexTech/kumoss/client/cli/internal/home"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
	"github.com/spf13/cobra"
)

// NewUICmd adds `kumoss ui`, the dashboard, and makes bare `kumoss` open it
// on a terminal. Anywhere else bare `kumoss` prints the help, as it did.
func NewUICmd(root *cobra.Command, flags *cli.Flags) *cobra.Command {
	cmd := &cobra.Command{
		Use:   "ui",
		Short: "Open the dashboard: live status, logs, doctor and configuration",
		Long: "Open the full-screen dashboard, also what `kumoss` alone opens on a\n" +
			"terminal.\n\n" +
			"Status lists every container, refreshed every few seconds, with the\n" +
			"health probes; it starts, stops, restarts and recreates the selected\n" +
			"service, and brings the whole stack up or down. Stopping, recreating\n" +
			"and bringing the stack down ask first. Logs follows one service or all\n" +
			"of them, with a filter. Doctor runs the same checks as `kumoss doctor`.\n" +
			"Config opens one section of the wizard, or the whole init wizard, and\n" +
			"returns to the dashboard once it is applied.\n\n" +
			"Press ? inside for every key.",
		Args: cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			return openDashboard(cmd, flags)
		},
	}
	root.AddCommand(cmd)
	root.Args = cobra.NoArgs
	root.RunE = func(cmd *cobra.Command, _ []string) error {
		if !ui.New(cmd.OutOrStdout(), cmd.InOrStdin()).Interactive {
			return cmd.Help()
		}
		return openDashboard(cmd, flags)
	}
	return cmd
}

var errNotATerminal = errors.New("the dashboard needs a terminal; use kumoss status or kumoss logs instead")

func openDashboard(cmd *cobra.Command, flags *cli.Flags) error {
	t := ui.New(cmd.OutOrStdout(), cmd.InOrStdin())
	if !t.Interactive {
		return errNotATerminal
	}
	_, src := home.Resolve(flags.HomeOverride)
	return dashboard.Run(cmd.Context(), dashboard.NewBackend(flags.Home, src), t.Dark)
}
