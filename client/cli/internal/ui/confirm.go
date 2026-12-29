// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package ui

import (
	"bufio"
	"errors"
	"fmt"
	"io"
	"strings"

	"charm.land/huh/v2"
)

// Confirm asks a yes/no question that defaults to no. A terminal gets a huh
// confirm; anything else reads one line, where only y or yes is a yes and EOF
// is a no, so a piped run never confirms anything by accident.
func (t *Term) Confirm(in io.Reader, question, description, yes, no string) (bool, error) {
	if !t.Interactive {
		fmt.Fprintf(t.W, "%s [y/N]: ", question)
		line, err := bufio.NewReader(in).ReadString('\n')
		if err != nil && line == "" {
			return false, nil
		}
		switch strings.ToLower(strings.TrimSpace(line)) {
		case "y", "yes":
			return true, nil
		}
		return false, nil
	}
	ok := false
	err := huh.NewForm(huh.NewGroup(
		huh.NewConfirm().
			Title(question).
			Description(description).
			Affirmative(yes).
			Negative(no).
			Value(&ok),
	)).WithTheme(HuhThemeFor(t.Dark)).WithShowHelp(false).Run()
	if errors.Is(err, huh.ErrUserAborted) {
		return false, nil
	}
	return ok, err
}
