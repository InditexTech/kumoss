// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package cmd

import (
	"context"
	"fmt"
	"io"
	"os"

	"github.com/InditexTech/kumoss/client/cli/internal/cli"
	"github.com/InditexTech/kumoss/client/cli/internal/docker"
	"github.com/InditexTech/kumoss/client/cli/internal/home"
	"github.com/InditexTech/kumoss/client/cli/internal/state"
	"github.com/InditexTech/kumoss/client/cli/internal/ui"
	"github.com/spf13/cobra"
)

func NewUninstallCmd(root *cobra.Command, flags *cli.Flags) *cobra.Command {
	var purge bool
	cmd := &cobra.Command{
		Use:   "uninstall [--purge]",
		Short: "Stop the stack and delete the managed home",
		Long: "Stop the Kumoss stack and delete the managed home directory.\n\n" +
			"A directory without a kumoss.yaml is refused: --home takes any path, so\n" +
			"only a home that init created is ever deleted.\n\n" +
			"It runs `docker compose down -v` against the managed home, which stops\n" +
			"the containers and deletes the data volumes, then removes the home and\n" +
			"the persisted --home pointer. The binary and the pulled images are left\n" +
			"alone; remove ~/.local/bin/kumoss yourself for a full uninstall.\n\n" +
			"With --purge it does the same without asking first.",
		RunE: func(cmd *cobra.Command, _ []string) error {
			h := flags.Home
			if _, err := os.Stat(h.Root); os.IsNotExist(err) {
				// Still drop the pointer, or a later init resolves to a
				// directory that is gone.
				if err := home.ClearPointerFor(h.Root); err != nil {
					return err
				}
				fmt.Fprintf(cmd.OutOrStdout(), "Nothing to uninstall: %s does not exist.\n", h.Root)
				return nil
			}
			// --home takes any path, so a typo must not cost a directory.
			// kumoss.yaml is what init writes and nothing else creates.
			managed, err := state.StateFileExist(h.StateFile())
			if err != nil {
				return err
			}
			if !managed {
				return fmt.Errorf("%s is not a Kumoss home (no %s); refusing to delete it", h.Root, h.StateFile())
			}
			t := ui.New(cmd.OutOrStdout(), cmd.InOrStdin())
			if !purge {
				ok, err := t.Confirm(cmd.InOrStdin(),
					fmt.Sprintf("Stop the stack and delete %s, including its data volumes?", h.Root),
					"This cannot be undone: the database and the stored artifacts go with it.",
					"Delete everything", "Keep it")
				if err != nil {
					return err
				}
				if !ok {
					t.Print(t.Note("info", "", "Aborted; nothing was removed."))
					return nil
				}
			}

			// A half-written home may lack the compose files, and then there
			// is nothing running to stop.
			if _, err := os.Stat(h.ComposeFile()); err == nil {
				c := docker.NewCompose(h)
				err := t.RunSteps(cmd.Context(), []ui.Step{{
					Title: "Stop the stack and delete its volumes",
					Run: func(ctx context.Context, w io.Writer) error {
						c.SetOutput(w)
						return c.Down(ctx, true)
					},
				}}, ui.StepOptions{Verbose: flags.Verbose, Raw: cmd.ErrOrStderr()})
				if err != nil {
					return err
				}
			} else {
				fmt.Fprintf(cmd.ErrOrStderr(), "No %s; skipping docker compose down.\n", h.ComposeFile())
			}

			if err := os.RemoveAll(h.Root); err != nil {
				return err
			}
			if err := home.ClearPointerFor(h.Root); err != nil {
				return err
			}
			t.Print(t.Note("ok", "", "Removed "+h.Root+"."))
			return nil
		},
	}
	cmd.Flags().BoolVar(&purge, "purge", false, "do not ask for confirmation")
	root.AddCommand(cmd)
	return cmd
}
