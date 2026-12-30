// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package cmd

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"strings"

	"charm.land/fang/v2"
	"charm.land/huh/v2"
	cmd "github.com/InditexTech/kumoss/client/cli/cmd/kumoss"
	"github.com/InditexTech/kumoss/client/cli/internal/buildinfo"
	"github.com/InditexTech/kumoss/client/cli/internal/cli"
	"github.com/InditexTech/kumoss/client/cli/internal/home"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
	"github.com/charmbracelet/x/term"
	"github.com/spf13/cobra"
)

// Execute runs the command through fang, which styles the help, the usage and
// the errors, and adds the completion and man commands.
func Execute(command *cobra.Command) {
	addWordmark(command, os.Args[1:])
	err := fang.Execute(context.Background(), command,
		fang.WithVersion(buildinfo.Version),
		fang.WithColorSchemeFunc(ui.FangColorScheme),
		fang.WithErrorHandler(errorHandler(command.ErrOrStderr())),
	)
	if err != nil {
		os.Exit(1)
	}
}

// addWordmark puts the KUMOSS logo above the root help on a terminal. fang
// draws its own help, so the logo rides in Long, and only when the root help
// is what was asked for: every other command, `kumoss man` and piped output
// keep the plain text.
func addWordmark(root *cobra.Command, args []string) {
	if len(args) != 1 || (args[0] != "--help" && args[0] != "-h" && args[0] != "help") {
		return
	}
	t := ui.New(root.OutOrStdout(), nil)
	if mark := t.Wordmark(versionLine()); mark != "" {
		root.Long = mark + "\n" + root.Long
	}
}

// versionLine is the version and stack tag under the logo.
func versionLine() string {
	return "kumoss " + buildinfo.Version + " · stack " + buildinfo.KumossTag()
}

// errorHandler styles the error on a terminal. Anything else gets the plain
// "kumoss: <error>" line the CLI always printed, so a script's stderr reads
// the same as before.
func errorHandler(stderr io.Writer) fang.ErrorHandler {
	return func(w io.Writer, styles fang.Styles, err error) {
		f, ok := stderr.(term.File)
		tty := ok && term.IsTerminal(f.Fd())
		switch {
		case !tty:
			fmt.Fprintln(stderr, "kumoss:", err)
		case errors.Is(err, huh.ErrUserAborted):
			// Leaving a form is a choice, not a failure: no error box and no
			// usage hint, just what it left behind.
			t := ui.New(stderr, nil)
			t.Print(t.Note("warn", "cancelled", cancelledWhy(err)))
		default:
			fang.DefaultErrorHandler(w, styles, err)
		}
	}
}

func NewRootCmd() *cobra.Command {
	var envFlags cli.Flags

	root := &cobra.Command{
		Use:   "kumoss",
		Short: "Kumoss CLI",
		Long: "Kumoss CLI - A tool to install and operate Kumoss stack.\n\n" +
			"Run with no command on a terminal to open the dashboard: the live\n" +
			"status of every service, their logs, doctor and configuration.",
		Version:       buildinfo.Version,
		SilenceUsage:  true,
		SilenceErrors: true,
		PersistentPreRunE: func(_ *cobra.Command, _ []string) error {
			// Resolved here, once parsing is done; empty for commands that
			// never registered --home.
			envFlags.Home = home.FromFlag(envFlags.HomeOverride)
			ui.SetDebug(envFlags.Debug)
			return nil
		},
	}
	envFlags.RegisterGlobal(root)

	AddChildCommands(root, &envFlags)

	return root
}

func AddChildCommands(rootCmd *cobra.Command, env *cli.Flags) {
	cmd.NewVersionCmd(rootCmd, env)
	cmd.NewInitCmd(rootCmd, env)
	cmd.NewRunCmd(rootCmd, env)
	cmd.NewStatusCmd(rootCmd, env)
	cmd.NewLogsCmd(rootCmd, env)
	cmd.NewConfigCmd(rootCmd, env)
	cmd.NewDoctorCmd(rootCmd, env)
	cmd.NewHomeCmd(rootCmd, env)
	cmd.NewUninstallCmd(rootCmd, env)
	cmd.NewSelfInstallCmd(rootCmd, env)
	cmd.NewUICmd(rootCmd, env)
	cmd.NewHelpCmd(rootCmd, env)
}

// cancelledWhy is what a cancelled form left behind: the context the command
// wrapped around huh's error. A bare one makes no claim about the files.
func cancelledWhy(err error) string {
	why := strings.TrimPrefix(err.Error(), huh.ErrUserAborted.Error())
	why = strings.TrimPrefix(why, ": ")
	if why == "" {
		return "stopped at your request"
	}
	return why
}
