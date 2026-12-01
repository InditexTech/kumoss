// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package tui

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"net/url"
	"os"
	"regexp"
	"strconv"
	"strings"

	"github.com/InditexTech/kumoss/client/cli/internal/state"
)

// iacUID is the user the iac container runs as, from services/iac/Dockerfile.
// A mounted credential file has to be readable by it.
const iacUID = 10001

// credentialFile validates a path the wizard will bind-mount into the iac
// container, in the three ways the mount can be there and still not work: the
// path is a shell's and not Docker's, the file is missing, or the container's
// user cannot read it.
//
// Docker creates an empty directory for a bind source that does not exist, so
// without this the stack starts and the provider reports a credential file it
// cannot read at a path that looks right. The answer is checked against the
// resolved path, which is also what gets stored.
func credentialFile(v string) error {
	if err := required(v); err != nil {
		return err
	}
	path := state.HostPath(v)
	info, err := os.Stat(path)
	switch {
	case errors.Is(err, fs.ErrNotExist):
		return fmt.Errorf("no file at %s", path)
	case err != nil:
		return fmt.Errorf("%s: cannot be read", path)
	case info.IsDir():
		return fmt.Errorf("%s is a directory: name the key file itself", path)
	}
	// Getuid is -1 on Windows, where these bits mean nothing anyway.
	if uid := os.Getuid(); uid >= 0 && uid != iacUID && info.Mode().Perm()&0o004 == 0 {
		return fmt.Errorf("%s is readable by its owner only, and the iac container runs as uid %d: chmod o+r it, or paste the JSON instead", path, iacUID)
	}
	return nil
}

// required is the validator for a field the stack cannot start without. The
// word matches the title suffix, so the error repeats what the user read.
func required(v string) error {
	if strings.TrimSpace(v) == "" {
		return errors.New("required")
	}
	return nil
}

// optionalMappingPrefix validates MAPPING_PREFIX_IDENTIFIER the way the
// mapping service does at startup, so a bad prefix fails here instead of in a
// crash-looping container. Empty is valid: only full URLs resolve then.
func optionalMappingPrefix(v string) error {
	raw := strings.TrimSpace(v)
	if raw == "" {
		return nil
	}
	u, err := url.Parse(raw)
	if err != nil {
		return errors.New("not a URL")
	}
	switch {
	case u.Scheme != "https" || u.Host == "":
		return errors.New("must be https:// with a host, e.g. https://github.com/my-org/")
	case u.User != nil:
		return errors.New("must not embed a password or token")
	case strings.ContainsAny(raw, "?#"):
		return errors.New("must not carry a query or fragment")
	}
	return nil
}

// Compacts a pasted service-account key onto one line: the .env format gives a
// variable one line, so pretty-printed JSON would land as several broken ones.
// Terraform, which reads GOOGLE_CREDENTIALS, accepts the compact form.
func jsonKey(v string) error {
	_, err := normalizeKey(v)
	return err
}

// normalizeKey turns what a terminal paste leaves in a single-line field back
// into a service-account key, and returns it compacted.
//
// The field the key is pasted into is one line, so the text field collapses the
// newlines and tabs of a pretty-printed file to spaces before anything sees it.
// Between the JSON tokens that is harmless, but a terminal that pastes without
// bracketing delivers the same characters raw, and a control character inside a
// JSON string is what encoding/json rejects. Both are repaired here instead of
// being reported as "not a JSON key", which is a message the user cannot act on
// when the field is masked and they cannot read back what went in.
//
// The returned string is what should be stored: one line, so the .env writer
// and Terraform both get the form they want.
func normalizeKey(v string) (string, error) {
	raw := strings.TrimSpace(v)
	// A key copied out of a shell command often carries its quotes along.
	if len(raw) > 1 && (raw[0] == '\'' && raw[len(raw)-1] == '\'') {
		raw = strings.TrimSpace(raw[1 : len(raw)-1])
	}
	if raw == "" {
		return "", errors.New("required")
	}
	var buf bytes.Buffer
	if err := json.Compact(&buf, []byte(escapeRawControls(raw))); err != nil {
		return "", errors.New("not a JSON key: paste the whole service-account file")
	}
	if buf.Len() == 0 || buf.Bytes()[0] != '{' {
		return "", errors.New("not a JSON key: paste the whole service-account file, braces included")
	}
	return buf.String(), nil
}

// escapeRawControls escapes the control characters that sit inside a JSON
// string literal, where the format demands an escape and a paste can leave the
// byte itself. Everything outside a string is left alone: there a control
// character is only whitespace, which the parser already accepts.
func escapeRawControls(raw string) string {
	if !strings.ContainsFunc(raw, func(r rune) bool { return r < 0x20 }) {
		return raw
	}
	var (
		out      strings.Builder
		inString bool
		escaped  bool
	)
	out.Grow(len(raw))
	for i := range len(raw) {
		c := raw[i]
		switch {
		case escaped:
			escaped = false
		case inString && c == '\\':
			escaped = true
		case c == '"':
			inString = !inString
		}
		if inString && c < 0x20 {
			switch c {
			case '\n':
				out.WriteString(`\n`)
			case '\r':
				out.WriteString(`\r`)
			case '\t':
				out.WriteString(`\t`)
			default:
				fmt.Fprintf(&out, `\u%04x`, c)
			}
			continue
		}
		out.WriteByte(c)
	}
	return out.String()
}

// email is a loose check: enough to catch a typo, not an RFC 5322 parser.
func email(v string) error {
	at := strings.IndexByte(v, '@')
	if at < 1 || at == len(v)-1 || strings.ContainsAny(v, " \t") {
		return errors.New("enter a valid email")
	}
	return nil
}

// floatRange accepts a number in [min, max], or blank — which is how the
// optional LLM knobs say "keep the repo's value".
func floatRange(min, max float64) func(string) error {
	return func(v string) error {
		if strings.TrimSpace(v) == "" {
			return nil
		}
		f, err := strconv.ParseFloat(strings.TrimSpace(v), 64)
		if err != nil {
			return errors.New("enter a number")
		}
		if f < min || f > max {
			return errors.New("out of range")
		}
		return nil
	}
}

// floatMin accepts a number >= min, or blank (see floatRange).
func floatMin(min float64) func(string) error {
	return func(v string) error {
		if strings.TrimSpace(v) == "" {
			return nil
		}
		f, err := strconv.ParseFloat(strings.TrimSpace(v), 64)
		if err != nil {
			return errors.New("enter a number")
		}
		if f < min {
			return errors.New("must not be negative")
		}
		return nil
	}
}

// intMin accepts a whole number >= min, or blank (see floatRange).
func intMin(min int) func(string) error {
	return func(v string) error {
		if strings.TrimSpace(v) == "" {
			return nil
		}
		n, err := strconv.Atoi(strings.TrimSpace(v))
		if err != nil {
			return errors.New("enter a whole number")
		}
		if n < min {
			return errors.New("must be at least " + strconv.Itoa(min))
		}
		return nil
	}
}

// azureAccount accepts an Azure storage account name: 3-24 lowercase letters
// and digits, as the portal enforces.
func azureAccount(v string) error {
	if !azureAccountPattern.MatchString(strings.TrimSpace(v)) {
		return errors.New("3-24 lowercase letters and digits")
	}
	return nil
}

var azureAccountPattern = regexp.MustCompile(`^[a-z0-9]{3,24}$`)

// minLen rejects a value shorter than n characters, after trimming: the
// RustFS entrypoint trims before the binary sees it, so padding is not length.
func minLen(n int, why string) func(string) error {
	return func(v string) error {
		if len([]rune(strings.TrimSpace(v))) < n {
			return fmt.Errorf("at least %d characters: %s", n, why)
		}
		return nil
	}
}
