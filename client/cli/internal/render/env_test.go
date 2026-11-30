// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package render

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/InditexTech/kumoss/client/cli/internal/state"
)

func envPathsIn(t *testing.T) EnvPaths {
	t.Helper()
	dir := t.TempDir()
	return EnvPaths{
		Core:          filepath.Join(dir, "core", ".env"),
		IAC:           filepath.Join(dir, "iac", ".env"),
		Notifications: filepath.Join(dir, "notif", ".env"),
		Mapping:       filepath.Join(dir, "mapping", ".env"),
	}
}

// A fresh install gets a token per service, and the files hold them.
func TestWriteGeneratesTokensAndWritesEveryFile(t *testing.T) {
	p := envPathsIn(t)
	s := &state.State{}
	e := &Env{Samples: &Samples{
		Core:          ParseSample("KUMOSS_IAC_TOKEN=\n"),
		IAC:           ParseSample("KUMOSS_IAC_TOKEN=\n"),
		Notifications: ParseSample("KUMOSS_NOTIFICATIONS_TOKEN=\n"),
	}}
	if err := e.Write(p, s); err != nil {
		t.Fatalf("Write: %v", err)
	}

	if s.Secrets.IACToken == "" || s.Secrets.NotificationsToken == "" {
		t.Fatal("tokens not generated onto the state")
	}
	// The same token must reach core and iac, or the core's bearer is rejected.
	core := ReadEnv(p.Core)
	iac := ReadEnv(p.IAC)
	if core["KUMOSS_IAC_TOKEN"] != s.Secrets.IACToken || iac["KUMOSS_IAC_TOKEN"] != s.Secrets.IACToken {
		t.Errorf("iac token differs between files: core=%q iac=%q", core["KUMOSS_IAC_TOKEN"], iac["KUMOSS_IAC_TOKEN"])
	}
	if ReadEnv(p.Notifications)["KUMOSS_NOTIFICATIONS_TOKEN"] != s.Secrets.NotificationsToken {
		t.Error("notifications token not written")
	}
}

// The files hold secrets, so they must not be world-readable.
func TestWriteUsesOwnerOnlyPermissions(t *testing.T) {
	p := envPathsIn(t)
	if err := (&Env{Samples: &Samples{Core: ParseSample("A=1\n"), IAC: ParseSample("B=2\n"), Notifications: ParseSample("C=3\n")}}).Write(p, &state.State{}); err != nil {
		t.Fatalf("Write: %v", err)
	}
	for _, path := range []string{p.Core, p.IAC, p.Notifications} {
		info, err := os.Stat(path)
		if err != nil {
			t.Fatalf("stat %s: %v", path, err)
		}
		if perm := info.Mode().Perm(); perm != 0o600 {
			t.Errorf("%s mode = %o, want 600", path, perm)
		}
	}
}

// Each file carries only its own vars: a cloud key in the notifications file
// is handed to a container that never reads it.
func TestEnvFilesKeepVarsInTheirOwnFile(t *testing.T) {
	p := envPathsIn(t)
	s := &state.State{
		LLM:     state.LLM{Credentials: map[string]string{"ANTHROPIC_API_KEY": "sk-ant"}},
		Cloud:   state.Cloud{AWS: &state.AWSAuth{Method: "static", AccessKey: "ak", SecretKey: "sk", Region: "eu-west-1"}},
		Git:     state.Git{User: "bot", Token: "ghp"},
		Storage: state.Storage{Credentials: map[string]string{"STORAGE_ACCOUNT_KEY": "az"}},
		Engine:  state.Engine{Binary: "tofu"},
	}
	e := &Env{Samples: &Samples{
		Core:          ParseSample("KUMOSS_IAC_TOKEN=\nKUMOSS_NOTIFICATIONS_TOKEN=\n"),
		IAC:           ParseSample("KUMOSS_IAC_TOKEN=\nIAC_BINARY=tofu\n"),
		Notifications: ParseSample("KUMOSS_NOTIFICATIONS_TOKEN=\nLOG_LEVEL=INFO\n"),
	}}
	files := e.Files(p, s)

	core := files[p.Core]
	if core["ANTHROPIC_API_KEY"] != "sk-ant" || core["GIT_TOKEN"] != "ghp" || core["STORAGE_ACCOUNT_KEY"] != "az" {
		t.Errorf("core lost its own vars: %v", core)
	}
	for _, k := range []string{"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "IAC_BINARY", "LOG_LEVEL"} {
		if _, ok := core[k]; ok {
			t.Errorf("core carries %s", k)
		}
	}

	iac := files[p.IAC]
	if iac["AWS_ACCESS_KEY_ID"] != "ak" || iac["AWS_REGION"] != "eu-west-1" {
		t.Errorf("iac lost its cloud vars: %v", iac)
	}
	for _, k := range []string{"ANTHROPIC_API_KEY", "GIT_TOKEN", "STORAGE_ACCOUNT_KEY", "KUMOSS_NOTIFICATIONS_TOKEN"} {
		if _, ok := iac[k]; ok {
			t.Errorf("iac carries %s", k)
		}
	}

	notif := files[p.Notifications]
	if notif["LOG_LEVEL"] != "INFO" {
		t.Errorf("notifications lost its sample value: %v", notif)
	}
	for _, k := range []string{"ANTHROPIC_API_KEY", "AWS_ACCESS_KEY_ID", "GIT_TOKEN", "STORAGE_ACCOUNT_KEY", "IAC_BINARY"} {
		if _, ok := notif[k]; ok {
			t.Errorf("notifications carries %s", k)
		}
	}
	// The bearer token still reaches both ends, or the sidecar rejects the call.
	if core["KUMOSS_IAC_TOKEN"] != iac["KUMOSS_IAC_TOKEN"] || core["KUMOSS_NOTIFICATIONS_TOKEN"] != notif["KUMOSS_NOTIFICATIONS_TOKEN"] {
		t.Error("bearer token differs between core and its sidecar")
	}
}

// An existing token is kept: rotating breaks a stack holding the old value.
func TestWriteKeepsExistingTokens(t *testing.T) {
	p := envPathsIn(t)
	s := &state.State{Secrets: state.Secrets{IACToken: "keep-me", NotificationsToken: "keep-me-too"}}
	e := &Env{Samples: &Samples{Core: ParseSample("KUMOSS_IAC_TOKEN=\n"), IAC: ParseSample("KUMOSS_IAC_TOKEN=\n"), Notifications: ParseSample("KUMOSS_NOTIFICATIONS_TOKEN=\n")}}
	if err := e.Write(p, s); err != nil {
		t.Fatalf("Write: %v", err)
	}
	if got := ReadEnv(p.Core)["KUMOSS_IAC_TOKEN"]; got != "keep-me" {
		t.Errorf("token rotated: %q", got)
	}
}

// LoadSecrets reads what the files hold, so the caller can offer rotation.
func TestLoadSecretsReadsTheFiles(t *testing.T) {
	p := envPathsIn(t)
	if err := writeEnv(p.Core, map[string]string{
		"KUMOSS_IAC_TOKEN":        "core-token",
		"KUMOSS_SQL_DATABASE_URL": "postgresql://postgres:s3cret@core-db:5432/kumoss",
	}); err != nil {
		t.Fatalf("writeEnv: %v", err)
	}
	got, found := LoadSecrets(p)
	if !found {
		t.Fatal("found = false, want true when a file exists")
	}
	if got.IACToken != "core-token" {
		t.Errorf("IACToken = %q", got.IACToken)
	}
	if got.CoreDBPassword != "s3cret" {
		t.Errorf("CoreDBPassword = %q", got.CoreDBPassword)
	}
}

// A fresh install has no files, and that is not an error.
func TestLoadSecretsReportsNothingWhenNoFiles(t *testing.T) {
	if _, found := LoadSecrets(envPathsIn(t)); found {
		t.Error("found = true for a fresh install")
	}
}

// Fill copies the existing values across and leaves the rotated keys empty, so
// Write generates fresh ones for exactly those.
func TestFillRespectsRotation(t *testing.T) {
	s := &state.State{}
	existing := state.Secrets{IACToken: "old-iac", NotificationsToken: "old-notif"}
	Fill(s, existing, []string{"KUMOSS_IAC_TOKEN"})

	if s.Secrets.IACToken != "" {
		t.Errorf("rotated token kept: %q", s.Secrets.IACToken)
	}
	if s.Secrets.NotificationsToken != "old-notif" {
		t.Errorf("unrotated token lost: %q", s.Secrets.NotificationsToken)
	}
}

// Without samples the built-in list must still match docker-compose.yml.
func TestFallbackFilesMatchTheComposeDefaults(t *testing.T) {
	p := envPathsIn(t)
	if err := (&Env{}).Write(p, &state.State{}); err != nil {
		t.Fatalf("Write: %v", err)
	}
	core := ReadEnv(p.Core)
	if core["RUSTFS_ACCESS_KEY"] != "rustfsadmin" || core["RUSTFS_SECRET_KEY"] != "rustfsadmin" {
		t.Errorf("rustfs keys = %q/%q, want the compose defaults", core["RUSTFS_ACCESS_KEY"], core["RUSTFS_SECRET_KEY"])
	}
	if want := "postgresql://postgres:postgres@core-db:5432/kumoss"; core["KUMOSS_SQL_DATABASE_URL"] != want {
		t.Errorf("database url = %q, want %q", core["KUMOSS_SQL_DATABASE_URL"], want)
	}
}

// dbPassword must survive a colon inside the password and a @ in the userinfo.
func TestDBPassword(t *testing.T) {
	cases := []struct{ url, want string }{
		{"postgresql://postgres:s3cret@core-db:5432/kumoss", "s3cret"},
		{"postgresql://postgres:a:b:c@core-db:5432/kumoss", "a:b:c"},
		{"postgresql://postgres@core-db:5432/kumoss", ""},
		{"not a url", ""},
		{"", ""},
	}
	for _, c := range cases {
		if got := dbPassword(c.url); got != c.want {
			t.Errorf("dbPassword(%q) = %q, want %q", c.url, got, c.want)
		}
	}
}

// Sorted so two runs diff cleanly, and an empty value stays as KEY=: compose
// reads missing and empty differently.
func TestWriteEnvSortsAndKeepsEmptyKeys(t *testing.T) {
	path := filepath.Join(t.TempDir(), "x.env")
	if err := writeEnv(path, map[string]string{"B": "2", "A": "", "C": "3"}); err != nil {
		t.Fatalf("writeEnv: %v", err)
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read: %v", err)
	}
	if got, want := string(raw), "A=\nB=2\nC=3\n"; got != want {
		t.Errorf("content = %q, want %q", got, want)
	}
}

// ReadEnv tolerates comments, blanks, junk and quotes: a hand-edited file must
// not block the run.
func TestReadEnvToleratesHandEdits(t *testing.T) {
	path := filepath.Join(t.TempDir(), "x.env")
	body := "# comment\n\nA=1\nB=\"two\"\nno equals sign\nC='three'\n"
	if err := os.WriteFile(path, []byte(body), 0o600); err != nil {
		t.Fatalf("write: %v", err)
	}
	got := ReadEnv(path)
	if got["A"] != "1" || got["B"] != "two" || got["C"] != "three" {
		t.Errorf("parsed = %v", got)
	}
	if _, ok := got["no equals sign"]; ok {
		t.Error("malformed line was parsed")
	}
}

// CloudVars writes only the picked clouds; the cloud step nils the rest.
func TestCloudVarsOnlyWritesPickedClouds(t *testing.T) {
	got := CloudVars(state.Cloud{
		AWS:   &state.AWSAuth{Method: "static", AccessKey: "ak", SecretKey: "sk", Region: "eu-west-1"},
		Azure: &state.AzureAuth{TenantID: "t", ClientID: "c", ClientSecret: "s"},
	})
	if got["AWS_ACCESS_KEY_ID"] != "ak" || got["AWS_REGION"] != "eu-west-1" {
		t.Errorf("aws vars = %v", got)
	}
	if got["ARM_TENANT_ID"] != "t" {
		t.Errorf("azure vars = %v", got)
	}
	// ARM_SUBSCRIPTION_ID is supplied per request by the frontend, never here.
	if _, ok := got["ARM_SUBSCRIPTION_ID"]; ok {
		t.Error("ARM_SUBSCRIPTION_ID written to the env file")
	}
	if _, ok := got["GOOGLE_APPLICATION_CREDENTIALS"]; ok {
		t.Error("unpicked GCP wrote a var")
	}
}

// The AWS named-profile method writes AWS_PROFILE instead of static keys.
func TestCloudVarsAWSProfile(t *testing.T) {
	got := CloudVars(state.Cloud{AWS: &state.AWSAuth{Method: "profile", Profile: "corp"}})
	if got["AWS_PROFILE"] != "corp" {
		t.Errorf("AWS_PROFILE = %q", got["AWS_PROFILE"])
	}
	if _, ok := got["AWS_ACCESS_KEY_ID"]; ok {
		t.Error("profile method also wrote static keys")
	}
}

// Long enough and different each call, or every install shares a token.
func TestRandomHexIsUniqueAndLong(t *testing.T) {
	a, b := randomHex(), randomHex()
	if a == b {
		t.Fatal("two calls returned the same value")
	}
	if len(a) != 64 || strings.Trim(a, "0123456789abcdef") != "" {
		t.Errorf("randomHex = %q, want 64 hex chars", a)
	}
}

// Replace by rename, not truncate: these files are the only copy of the stack's
// bearer tokens. A different inode means the target was renamed over.
func TestWriteEnvReplacesByRename(t *testing.T) {
	path := filepath.Join(t.TempDir(), "core", ".env")
	if err := writeEnv(path, map[string]string{"A": "1"}); err != nil {
		t.Fatalf("first write: %v", err)
	}
	before, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}

	if err := writeEnv(path, map[string]string{"B": "2"}); err != nil {
		t.Fatalf("second write: %v", err)
	}
	after, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if os.SameFile(before, after) {
		t.Error("the rewrite reused the same file: truncated in place, not renamed over")
	}

	got, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if string(got) != "B=2\n" {
		t.Errorf("content = %q", got)
	}
	if m := after.Mode().Perm(); m != 0o600 {
		t.Errorf("mode = %v, want 0600", m)
	}

	// No temp file left behind: it would be a second copy of the tokens.
	entries, err := os.ReadDir(filepath.Dir(path))
	if err != nil {
		t.Fatal(err)
	}
	if len(entries) != 1 {
		t.Errorf("directory holds %d files, want only .env", len(entries))
	}
}

// A pasted service-account key is pretty-printed JSON. The .env format gives a
// variable one line, so it must be compacted: written as-is it became several
// unquoted lines, and ReadEnv read back only the first one.
func TestGCPInlineJSONIsCompactedToOneLine(t *testing.T) {
	pretty := "{\n  \"type\": \"service_account\",\n  \"project_id\": \"p\"\n}"
	got := CloudVars(state.Cloud{GCP: &state.GCPAuth{Method: "json", InlineJSON: pretty}})["GOOGLE_CREDENTIALS"]
	if strings.Contains(got, "\n") {
		t.Errorf("GOOGLE_CREDENTIALS spans lines: %q", got)
	}
	if got != `{"type":"service_account","project_id":"p"}` {
		t.Errorf("GOOGLE_CREDENTIALS = %q", got)
	}

	path := filepath.Join(t.TempDir(), "x.env")
	if err := writeEnv(path, CloudVars(state.Cloud{GCP: &state.GCPAuth{Method: "json", InlineJSON: pretty}})); err != nil {
		t.Fatalf("writeEnv: %v", err)
	}
	if back := ReadEnv(path)["GOOGLE_CREDENTIALS"]; back != got {
		t.Errorf("round trip = %q, want %q", back, got)
	}
}

// A file an older version already wrote holds the key across lines. Reading
// only the first line truncated it, and the next write persisted that.
func TestReadEnvJoinsASpilledJSONKey(t *testing.T) {
	path := filepath.Join(t.TempDir(), "x.env")
	body := "GOOGLE_CREDENTIALS={\n  \"type\": \"service_account\"\n}\nAFTER=1\n"
	if err := os.WriteFile(path, []byte(body), 0o600); err != nil {
		t.Fatalf("write: %v", err)
	}
	got := ReadEnv(path)
	if got["GOOGLE_CREDENTIALS"] != `{"type": "service_account"}` {
		t.Errorf("GOOGLE_CREDENTIALS = %q", got["GOOGLE_CREDENTIALS"])
	}
	if got["AFTER"] != "1" {
		t.Errorf("AFTER = %q, the spilled lines swallowed the next key", got["AFTER"])
	}
}

// Bedrock and the AWS cloud share AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY.
// The core runs on the model's identity, so configuring IaC access must not
// move the LLM onto the infrastructure account. The iac engine still needs the
// infrastructure keys, and its region is AWS_REGION, not the model's
// AWS_REGION_NAME.
func TestEnvFilesKeepTheModelAccountApartFromTheCloudOne(t *testing.T) {
	p := envPathsIn(t)
	s := &state.State{
		LLM: state.LLM{Credentials: map[string]string{
			"AWS_ACCESS_KEY_ID":     "model-key",
			"AWS_SECRET_ACCESS_KEY": "model-secret",
			"AWS_REGION_NAME":       "us-east-1",
		}},
		Cloud: state.Cloud{AWS: &state.AWSAuth{Method: "static", AccessKey: "iac-key", SecretKey: "iac-secret", Region: "eu-west-1"}},
	}
	e := &Env{Samples: &Samples{
		Core:          ParseSample("KUMOSS_IAC_TOKEN=\n"),
		IAC:           ParseSample("KUMOSS_IAC_TOKEN=\n"),
		Notifications: ParseSample("KUMOSS_NOTIFICATIONS_TOKEN=\n"),
	}}
	files := e.Files(p, s)

	core, iac := files[p.Core], files[p.IAC]
	if core["AWS_ACCESS_KEY_ID"] != "model-key" || core["AWS_SECRET_ACCESS_KEY"] != "model-secret" {
		t.Errorf("core lost the model's identity: %v", core)
	}
	if core["AWS_REGION_NAME"] != "us-east-1" {
		t.Errorf("core AWS_REGION_NAME = %q", core["AWS_REGION_NAME"])
	}
	if iac["AWS_ACCESS_KEY_ID"] != "iac-key" || iac["AWS_SECRET_ACCESS_KEY"] != "iac-secret" {
		t.Errorf("iac lost the cloud's identity: %v", iac)
	}
	if iac["AWS_REGION"] != "eu-west-1" {
		t.Errorf("iac AWS_REGION = %q, want the infrastructure region", iac["AWS_REGION"])
	}
}

func TestObjectStorageEnvHoldsTheConsoleKeysAt0600(t *testing.T) {
	path := filepath.Join(t.TempDir(), "object-storage.env")
	s := &state.State{}
	s.Secrets.RustFSAccessKey = "ak"
	s.Secrets.RustFSSecretKey = "sk"

	if err := WriteObjectStorageEnv(path, s); err != nil {
		t.Fatalf("WriteObjectStorageEnv: %v", err)
	}

	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read: %v", err)
	}
	for _, want := range []string{"RUSTFS_ACCESS_KEY=ak", "RUSTFS_SECRET_KEY=sk"} {
		if !strings.Contains(string(raw), want) {
			t.Errorf("file is missing %q:\n%s", want, raw)
		}
	}
	info, err := os.Stat(path)
	if err != nil {
		t.Fatalf("stat: %v", err)
	}
	// Credentials, so the same mode as every other .env the CLI writes.
	if got := info.Mode().Perm(); got != 0o600 {
		t.Errorf("mode = %o, want 600", got)
	}
}

// The container falls back to rustfsadmin when the variables are absent, so a
// blank answer must write that rather than an empty value the core would not
// match.
func TestObjectStorageEnvFallsBackToTheContainerDefault(t *testing.T) {
	path := filepath.Join(t.TempDir(), "object-storage.env")
	if err := WriteObjectStorageEnv(path, &state.State{}); err != nil {
		t.Fatalf("WriteObjectStorageEnv: %v", err)
	}
	raw, _ := os.ReadFile(path)
	for _, want := range []string{"RUSTFS_ACCESS_KEY=rustfsadmin", "RUSTFS_SECRET_KEY=rustfsadmin"} {
		if !strings.Contains(string(raw), want) {
			t.Errorf("file is missing %q:\n%s", want, raw)
		}
	}
}

// The RustFS keys are the only secrets the wizard asks for rather than
// generating, so Fill must not overwrite a fresh answer with what the old
// .env files happen to hold.
func TestFillKeepsTheAnsweredConsoleKeys(t *testing.T) {
	s := &state.State{}
	s.Secrets.RustFSAccessKey = "typed-access"
	s.Secrets.RustFSSecretKey = "typed-secret"

	Fill(s, state.Secrets{
		RustFSAccessKey: "rustfsadmin",
		RustFSSecretKey: "rustfsadmin",
	}, nil)

	if s.Secrets.RustFSAccessKey != "typed-access" {
		t.Errorf("access key = %q, want the answer the wizard collected", s.Secrets.RustFSAccessKey)
	}
	if s.Secrets.RustFSSecretKey != "typed-secret" {
		t.Errorf("secret key = %q, want the answer the wizard collected", s.Secrets.RustFSSecretKey)
	}
}

// With no answer, the existing files still carry the pair over, or a
// reconfigure would reset a changed key back to the container default.
func TestFillCarriesTheConsoleKeysOverWhenUnanswered(t *testing.T) {
	s := &state.State{}

	Fill(s, state.Secrets{RustFSAccessKey: "stored", RustFSSecretKey: "stored-secret"}, nil)

	if s.Secrets.RustFSAccessKey != "stored" {
		t.Errorf("access key = %q, want the stored value", s.Secrets.RustFSAccessKey)
	}
	if s.Secrets.RustFSSecretKey != "stored-secret" {
		t.Errorf("secret key = %q, want the stored value", s.Secrets.RustFSSecretKey)
	}
}

// The console keys are collected by a form, so core/.env must carry the
// answer rather than whatever the sample declares. The core signs download
// links with them and RustFS has to accept the signature.
func TestCoreEnvCarriesTheAnsweredConsoleKeys(t *testing.T) {
	p := EnvPaths{Core: "/core/.env", IAC: "/iac/.env", Notifications: "/n/.env"}
	s := &state.State{}
	s.Secrets.RustFSAccessKey = "my-access"
	s.Secrets.RustFSSecretKey = "my-secret"

	e := &Env{Samples: &Samples{
		Core:          ParseSample("RUSTFS_ACCESS_KEY=rustfsadmin\nRUSTFS_SECRET_KEY=rustfsadmin\n"),
		IAC:           ParseSample(""),
		Notifications: ParseSample(""),
	}}
	core := e.Files(p, s)[p.Core]

	if got := core["RUSTFS_ACCESS_KEY"]; got != "my-access" {
		t.Errorf("RUSTFS_ACCESS_KEY = %q, want the answered key", got)
	}
	if got := core["RUSTFS_SECRET_KEY"]; got != "my-secret" {
		t.Errorf("RUSTFS_SECRET_KEY = %q, want the answered key", got)
	}
}

// Unanswered, the sample's value stands: a blank must not shadow it.
func TestCoreEnvKeepsTheSampleConsoleKeysWhenUnanswered(t *testing.T) {
	p := EnvPaths{Core: "/core/.env", IAC: "/iac/.env", Notifications: "/n/.env"}
	e := &Env{Samples: &Samples{
		Core:          ParseSample("RUSTFS_ACCESS_KEY=rustfsadmin\n"),
		IAC:           ParseSample(""),
		Notifications: ParseSample(""),
	}}

	core := e.Files(p, &state.State{})[p.Core]

	if got := core["RUSTFS_ACCESS_KEY"]; got != "rustfsadmin" {
		t.Errorf("RUSTFS_ACCESS_KEY = %q, want the sample value", got)
	}
}

// CloudEnvKeys is the filter the config command uses to keep a cloud variable
// out of the credential maps, so it has to list what CloudVars can write. A
// variable missing here is one that can be resurrected after the answer that
// produced it is gone.
func TestCloudEnvKeysCoversEveryCloudVar(t *testing.T) {
	every := state.Cloud{
		AWS:        &state.AWSAuth{Method: "static", AccessKey: "AKIA", SecretKey: "s", Region: "eu-west-1"},
		Azure:      &state.AzureAuth{TenantID: "t", ClientID: "c", ClientSecret: "s"},
		GCP:        &state.GCPAuth{Method: "json", InlineJSON: `{"type":"service_account"}`},
		OCI:        &state.OCIAuth{ConfigPath: "/keys/oci"},
		Kubernetes: &state.KubernetesAuth{KubeconfigPath: "/keys/kube"},
	}
	seen := map[string]bool{}
	for key := range CloudVars(every) {
		seen[key] = true
	}
	// The profile method writes keys the static one does not.
	every.AWS = &state.AWSAuth{Method: "profile", Profile: "prod", Region: "eu-west-1"}
	every.GCP = &state.GCPAuth{Method: "file", KeyFile: "/keys/sa.json"}
	for key := range CloudVars(every) {
		seen[key] = true
	}

	listed := map[string]bool{}
	for _, key := range CloudEnvKeys() {
		listed[key] = true
	}
	for key := range seen {
		if !listed[key] {
			t.Errorf("CloudVars writes %s, which CloudEnvKeys does not list", key)
		}
	}
	for key := range listed {
		if !seen[key] {
			t.Errorf("CloudEnvKeys lists %s, which CloudVars never writes", key)
		}
	}
}
