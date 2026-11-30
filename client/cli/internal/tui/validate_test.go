// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package tui

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// Whitespace is written to .env verbatim, so it must not pass as a value.
func TestRequired(t *testing.T) {
	for _, v := range []string{"", "   ", "\t\n"} {
		if err := required(v); err == nil {
			t.Errorf("required(%q) = nil, want error", v)
		}
	}
	if err := required(" x "); err != nil {
		t.Errorf("required(\" x \") = %v", err)
	}
}

// email is deliberately loose, but must catch the common typos.
func TestEmail(t *testing.T) {
	cases := []struct {
		in   string
		ok   bool
		note string
	}{
		{"a@b", true, "minimal valid"},
		{"bot@example.invalid", true, "valid"},
		{"@b", false, "no local part"},
		{"a@", false, "no domain"},
		{"ab", false, "no at sign"},
		{"a b@c", false, "space"},
		{"a@b\tc", false, "tab"},
	}
	for _, c := range cases {
		err := email(c.in)
		if (err == nil) != c.ok {
			t.Errorf("email(%q) = %v, want ok=%v (%s)", c.in, err, c.ok, c.note)
		}
	}
}

// Each must reject unparseable text and out-of-range numbers.
func TestFloatRange(t *testing.T) {
	check := floatRange(0, 1)
	for _, v := range []string{"0", "0.5", "1", " 0.25 ", ""} {
		if err := check(v); err != nil {
			t.Errorf("floatRange(0,1)(%q) = %v", v, err)
		}
	}
	for _, v := range []string{"-0.1", "1.1", "hot"} {
		if err := check(v); err == nil {
			t.Errorf("floatRange(0,1)(%q) = nil, want error", v)
		}
	}
}

func TestFloatMin(t *testing.T) {
	check := floatMin(0)
	if err := check("0"); err != nil {
		t.Errorf("floatMin(0)(\"0\") = %v", err)
	}
	if err := check("12.5"); err != nil {
		t.Errorf("floatMin(0)(\"12.5\") = %v", err)
	}
	for _, v := range []string{"-0.5", "many"} {
		if err := check(v); err == nil {
			t.Errorf("floatMin(0)(%q) = nil, want error", v)
		}
	}
}

// intMin must reject fractions: the target field is a whole token count.
func TestIntMin(t *testing.T) {
	check := intMin(1000)
	for _, v := range []string{"1000", "4096", " 2048 ", ""} {
		if err := check(v); err != nil {
			t.Errorf("intMin(1000)(%q) = %v", v, err)
		}
	}
	for _, v := range []string{"999", "1.5", "lots"} {
		if err := check(v); err == nil {
			t.Errorf("intMin(1000)(%q) = nil, want error", v)
		}
	}
}

// A pasted service-account key is pretty-printed JSON, which the .env format
// cannot hold on one line. The form refuses anything that is not JSON, so a
// truncated paste is caught here and not in the env file.
func TestJSONKeyAcceptsPrettyJSON(t *testing.T) {
	pretty := "{\n  \"type\": \"service_account\"\n}"
	if err := jsonKey(pretty); err != nil {
		t.Errorf("jsonKey(pretty) = %v, want nil", err)
	}
	for _, bad := range []string{"", "   ", "not json", "{\"type\": ", `"a string"`, "[1]"} {
		if err := jsonKey(bad); err == nil {
			t.Errorf("jsonKey(%q) = nil, want an error", bad)
		}
	}
}

// The key goes into a single-line field, so a paste reaches the validator with
// its newlines and tabs collapsed to spaces, or, from a terminal that pastes
// without bracketing, raw inside the JSON strings. Both are the same key.
func TestNormalizeKeyRepairsAPastedKey(t *testing.T) {
	want := `{"type":"service_account","private_key":"-----BEGIN-----\nabc\n-----END-----\n"}`
	for name, pasted := range map[string]string{
		"pretty":          "{\n  \"type\": \"service_account\",\n  \"private_key\": \"-----BEGIN-----\\nabc\\n-----END-----\\n\"\n}",
		"collapsed":       `{   "type": "service_account",   "private_key": "-----BEGIN-----\nabc\n-----END-----\n" }`,
		"shell quoted":    `'{"type":"service_account","private_key":"-----BEGIN-----\nabc\n-----END-----\n"}'`,
		"raw newlines":    "{\"type\":\"service_account\",\"private_key\":\"-----BEGIN-----\nabc\n-----END-----\n\"}",
		"raw tab in name": "{\"type\":\"service_account\",\"private_key\":\"-----BEGIN-----\\nabc\\n-----END-----\\n\"\t}",
	} {
		got, err := normalizeKey(pasted)
		if err != nil {
			t.Errorf("normalizeKey(%s) = %v, want nil", name, err)
			continue
		}
		if got != want {
			t.Errorf("normalizeKey(%s) = %q, want %q", name, got, want)
		}
	}
}

// A control character outside a string is whitespace and must not be escaped
// into the output, and one with no textual escape gets the \u form.
func TestEscapeRawControls(t *testing.T) {
	if got := escapeRawControls("{\n\"a\":\"b\"}"); got != "{\n\"a\":\"b\"}" {
		t.Errorf("escapeRawControls outside a string = %q, want it unchanged", got)
	}
	if got := escapeRawControls("{\"a\":\"b\x01\"}"); got != `{"a":"b\u0001"}` {
		t.Errorf("escapeRawControls(\\x01) = %q", got)
	}
	if got := escapeRawControls(`{"a":"b\"c"}` + "\n"); got != `{"a":"b\"c"}`+"\n" {
		t.Errorf("escapeRawControls with an escaped quote = %q", got)
	}
}

func TestMinLen(t *testing.T) {
	v := minLen(8, "RustFS rejects a shorter secret key")
	for _, bad := range []string{"", "pepe", "1234567"} {
		if err := v(bad); err == nil {
			t.Errorf("minLen(8) accepted %q", bad)
		}
	}
	for _, ok := range []string{"12345678", "SuperSecret12345"} {
		if err := v(ok); err != nil {
			t.Errorf("minLen(8) rejected %q: %v", ok, err)
		}
	}
	// Surrounding blanks are not length: the entrypoint trims before use.
	if err := v("  12345  "); err == nil {
		t.Error("minLen(8) counted surrounding blanks toward the length")
	}
}

// The console signs in through STS AssumeRole, which RustFS refuses outright
// when the root credential is shorter than the S3 minimums — while the S3 API
// still accepts it, so the failure is silent. Measured against rustfs 1.0.6:
// access key < 3 or secret key < 8 both yield "action not allowed".
func TestConsoleKeyValidatorsMatchRustFSMinimums(t *testing.T) {
	access, secret := consoleKeyValidators()
	if err := access("ab"); err == nil {
		t.Error("a 2-character access key was accepted; RustFS needs 3")
	}
	if err := access("abc"); err != nil {
		t.Errorf("a 3-character access key was rejected: %v", err)
	}
	if err := secret("pepe"); err == nil {
		t.Error("a 4-character secret key was accepted; RustFS needs 8")
	}
	if err := secret("12345678"); err != nil {
		t.Errorf("an 8-character secret key was rejected: %v", err)
	}
}

// The mapping service refuses to start on a bad prefix, so the form must.
// Empty is valid: only full https:// URLs resolve then.
func TestOptionalMappingPrefix(t *testing.T) {
	for _, ok := range []string{"", "https://github.com/my-org/", "https://github.com/my-org"} {
		if err := optionalMappingPrefix(ok); err != nil {
			t.Errorf("prefix %q was rejected: %v", ok, err)
		}
	}
	for _, bad := range []string{
		"github.com/my-org/",
		"http://github.com/my-org/",
		"https://user:token@github.com/my-org/",
		"https://github.com/my-org/?ref=main",
		"https://github.com/my-org/#readme",
	} {
		if err := optionalMappingPrefix(bad); err == nil {
			t.Errorf("prefix %q was accepted", bad)
		}
	}
}

// Docker creates an empty directory for a bind source that is not there, so a
// path with a typo has to be refused here: afterwards the stack starts and the
// provider reports a credential file it cannot read.
func TestCredentialFileChecksThePathIsAReadableFile(t *testing.T) {
	dir := t.TempDir()
	key := filepath.Join(dir, "sa.json")
	if err := os.WriteFile(key, []byte("{}"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := credentialFile(key); err != nil {
		t.Errorf("credentialFile(readable file) = %v, want nil", err)
	}
	if err := credentialFile(filepath.Join(dir, "absent.json")); err == nil {
		t.Error("a path with no file passed")
	}
	if err := credentialFile(dir); err == nil {
		t.Error("a directory passed")
	}
	if err := credentialFile("  "); err == nil {
		t.Error("a blank path passed")
	}
}

// The iac container runs as uid 10001, so a key only its owner can read is
// mounted and then unreadable: the gcloud file is 0600 by default.
func TestCredentialFileRejectsAnOwnerOnlyKey(t *testing.T) {
	if os.Getuid() < 0 || os.Getuid() == iacUID {
		t.Skip("the permission bits say nothing for this user")
	}
	key := filepath.Join(t.TempDir(), "adc.json")
	if err := os.WriteFile(key, []byte("{}"), 0o600); err != nil {
		t.Fatal(err)
	}
	err := credentialFile(key)
	if err == nil {
		t.Fatal("an owner-only key passed")
	}
	if !strings.Contains(err.Error(), "chmod o+r") {
		t.Errorf("error = %q, want the remedy in it", err)
	}
}

// The shell's shorthands are resolved before the check, so the error names the
// file the mount would use.
func TestCredentialFileResolvesTheHostPath(t *testing.T) {
	err := credentialFile("~/kumoss-no-such-key.json")
	if err == nil {
		t.Fatal("an absent key passed")
	}
	if strings.Contains(err.Error(), "~") {
		t.Errorf("error = %q, want the resolved path", err)
	}
}
