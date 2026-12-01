// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package state

import (
	"os"
	"path/filepath"
	"strings"
)

// HostPath resolves one of the credential paths above into something Docker can
// bind-mount: `~` and `$HOME` are the shell's, not the daemon's, and a compose
// volume source carries no shell.
//
// Without this, `~/.config/gcloud/application_default_credentials.json` reaches
// compose as a relative path, compose resolves it against src/, nothing is
// there, and Docker creates an empty directory and mounts that: the provider
// then reports a credential file it cannot read, pointing at a path that looks
// right. `$HOME` survives only because compose interpolates the variable
// itself, which needs HOME set in the environment compose runs in.
//
// A relative path is made absolute against the working directory, which is
// where the user typing it means, and not against src/, where compose would
// otherwise look.
//
// Empty stays empty: the callers read that as "no file", never as the working
// directory.
func HostPath(p string) string {
	raw := strings.TrimSpace(p)
	if raw == "" {
		return ""
	}
	// Expanded before ~, so $HOME/x and ~/x take the same path through here.
	if expanded := os.ExpandEnv(raw); expanded != "" {
		raw = expanded
	}
	if raw == "~" || strings.HasPrefix(raw, "~/") {
		if home, err := os.UserHomeDir(); err == nil {
			raw = filepath.Join(home, strings.TrimPrefix(raw[1:], "/"))
		}
	}
	if abs, err := filepath.Abs(raw); err == nil {
		return abs
	}
	return filepath.Clean(raw)
}
