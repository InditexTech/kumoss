// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package state

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// Save/Load round-trips the persisted fields and never carries a secret.
func TestSaveLoadRoundTripWithoutSecrets(t *testing.T) {
	path := filepath.Join(t.TempDir(), "kumoss.yaml")
	s := &State{
		SchemaVersion: 1,
		LLM:           LLM{Model: "anthropic/claude", SmallModel: "anthropic/haiku", Temperature: ptr(0.2), MaxOutputTokens: ptr(16000), Timeout: ptr(300.0)},
		Git:           Git{Provider: "GITHUB", AuthorName: "Bot", AuthorEmail: "bot@example.invalid"},
		Storage:       Storage{Provider: "S3", Bucket: "artifacts", TerraformStateBucket: "", Region: "eu-west-1"},
		Secrets:       Secrets{IACToken: "must-not-be-saved", NotificationsToken: "nor-this"},
		Cloud:         Cloud{AWS: &AWSAuth{Method: "static", AccessKey: "also-secret", Region: "eu-west-1"}},
	}
	if err := Save(path, s); err != nil {
		t.Fatalf("Save: %v", err)
	}

	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read: %v", err)
	}
	for _, secret := range []string{"must-not-be-saved", "nor-this", "also-secret"} {
		if strings.Contains(string(raw), secret) {
			t.Errorf("kumoss.yaml carries the secret %q", secret)
		}
	}

	got, err := Load(path)
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if got.SchemaVersion != 1 || got.LLM.Model != "anthropic/claude" || got.Git.Provider != "GITHUB" {
		t.Errorf("round-trip lost fields: %+v", got)
	}
	if got.Storage.Bucket != "artifacts" || got.Storage.Region != "eu-west-1" {
		t.Errorf("storage lost: %+v", got.Storage)
	}
	// Secrets never survive, by design.
	if got.Secrets.IACToken != "" {
		t.Error("a yaml:\"-\" secret was persisted")
	}
	// The cloud answers do: a reconfigure must not re-ask what it already
	// knows, and dropping them dropped the iac mount block too.
	if got.Cloud.AWS == nil || got.Cloud.AWS.Region != "eu-west-1" || got.Cloud.AWS.Method != "static" {
		t.Errorf("cloud answers lost: %+v", got.Cloud.AWS)
	}
	// The providers are re-derived from the models on load, not stored.
	if len(got.LLM.Providers) != 1 || got.LLM.Providers[0] != "anthropic" {
		t.Errorf("LLM.Providers = %v, want [anthropic]", got.LLM.Providers)
	}
}

// A partial file loads with zero values; the forms re-fill the gaps.
func TestLoadToleratesMissingKeys(t *testing.T) {
	path := filepath.Join(t.TempDir(), "kumoss.yaml")
	if err := os.WriteFile(path, []byte("schema_version: 1\nllm:\n  model: keep/me\n"), 0o600); err != nil {
		t.Fatalf("write: %v", err)
	}
	s, err := Load(path)
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if s.LLM.Model != "keep/me" {
		t.Errorf("model = %q", s.LLM.Model)
	}
	if s.Storage.Bucket != "" {
		t.Errorf("missing storage should be zero, got %q", s.Storage.Bucket)
	}
}

// A wrong type is a real error: it means the file is not ours.
func TestLoadRejectsWrongTypes(t *testing.T) {
	path := filepath.Join(t.TempDir(), "kumoss.yaml")
	if err := os.WriteFile(path, []byte("llm:\n  temperature: hot\n"), 0o600); err != nil {
		t.Fatalf("write: %v", err)
	}
	if _, err := Load(path); err == nil {
		t.Error("Load accepted a non-numeric temperature")
	}
}

func TestStateFileExist(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "kumoss.yaml")

	if exists, err := StateFileExist(path); err != nil || exists {
		t.Errorf("missing file: exists=%v err=%v, want false nil", exists, err)
	}

	if err := os.WriteFile(path, []byte("schema_version: 1\n"), 0o600); err != nil {
		t.Fatalf("write: %v", err)
	}
	if exists, err := StateFileExist(path); err != nil || !exists {
		t.Errorf("present file: exists=%v err=%v, want true nil", exists, err)
	}

	// A directory named kumoss.yaml is not a state file.
	dirPath := filepath.Join(dir, "dir.yaml")
	if err := os.Mkdir(dirPath, 0o700); err != nil {
		t.Fatalf("mkdir: %v", err)
	}
	if exists, err := StateFileExist(dirPath); err != nil || exists {
		t.Errorf("directory: exists=%v err=%v, want false nil", exists, err)
	}
}

// Save writes 0600: the file names this install's buckets and providers.
func TestSaveUsesOwnerOnlyPermissions(t *testing.T) {
	path := filepath.Join(t.TempDir(), "kumoss.yaml")
	if err := Save(path, &State{SchemaVersion: 1}); err != nil {
		t.Fatalf("Save: %v", err)
	}
	info, err := os.Stat(path)
	if err != nil {
		t.Fatalf("stat: %v", err)
	}
	if perm := info.Mode().Perm(); perm != 0o600 {
		t.Errorf("mode = %o, want 600", perm)
	}
}

// ptr is the address of a literal, for the optional tuning knobs.
func ptr[T any](v T) *T { return &v }

// A reconfigure reloads these, so losing them would re-ask every credential
// and drop the iac mount block. Only the secrets stay behind.
func TestCloudAnswersRoundTripWithoutTheirSecrets(t *testing.T) {
	path := filepath.Join(t.TempDir(), "kumoss.yaml")
	s := &State{SchemaVersion: 1, Cloud: Cloud{
		AWS:   &AWSAuth{Method: "profile", Profile: "corp", Region: "eu-west-1"},
		GCP:   &GCPAuth{Method: "file", KeyFile: "/keys/sa.json", InlineJSON: "the-whole-key"},
		Azure: &AzureAuth{TenantID: "t", ClientID: "c", ClientSecret: "azure-secret"},
		OCI:   &OCIAuth{ConfigPath: "/home/u/.oci/config"},
	}}
	if err := Save(path, s); err != nil {
		t.Fatalf("Save: %v", err)
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read: %v", err)
	}
	for _, secret := range []string{"the-whole-key", "azure-secret"} {
		if strings.Contains(string(raw), secret) {
			t.Errorf("kumoss.yaml carries the secret %q", secret)
		}
	}

	got, err := Load(path)
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if got.Cloud.GCP == nil || got.Cloud.GCP.KeyFile != "/keys/sa.json" {
		t.Errorf("gcp answers lost: %+v", got.Cloud.GCP)
	}
	if got.Cloud.AWS == nil || got.Cloud.AWS.Profile != "corp" {
		t.Errorf("aws answers lost: %+v", got.Cloud.AWS)
	}
	if got.Cloud.OCI == nil || got.Cloud.OCI.ConfigPath != "/home/u/.oci/config" {
		t.Errorf("oci answers lost: %+v", got.Cloud.OCI)
	}
	if got.Cloud.Azure == nil || got.Cloud.Azure.TenantID != "t" {
		t.Errorf("azure answers lost: %+v", got.Cloud.Azure)
	}
}

// The picked providers are derived from the two model ids: one vendor for both
// roles lists once, two vendors list in model order.
func TestLoadDerivesTheProvidersFromBothModels(t *testing.T) {
	for _, c := range []struct {
		model, small string
		want         []string
	}{
		{"anthropic/claude-sonnet-5-5", "anthropic/claude-haiku-5-5", []string{"anthropic"}},
		{"anthropic/claude-sonnet-5-5", "vertex_ai/gemini-3.8-flash", []string{"anthropic", "vertex_ai"}},
		{"no-prefix", "", nil},
	} {
		got := providersOf(c.model, c.small)
		if len(got) != len(c.want) {
			t.Errorf("providersOf(%q, %q) = %v, want %v", c.model, c.small, got, c.want)
			continue
		}
		for i := range got {
			if got[i] != c.want[i] {
				t.Errorf("providersOf(%q, %q) = %v, want %v", c.model, c.small, got, c.want)
			}
		}
	}
}

// The storage model drives the forms, the renderer and the drift report, so a
// load that lost it treated an external store as the bundled one. Files
// written before it was persisted carry only the provider, which names exactly
// one model.
func TestLoadKeepsAndDerivesTheStorageModel(t *testing.T) {
	dir := t.TempDir()
	write := func(t *testing.T, body string) *State {
		t.Helper()
		path := filepath.Join(dir, "kumoss.yaml")
		if err := os.WriteFile(path, []byte(body), 0o600); err != nil {
			t.Fatal(err)
		}
		s, err := Load(path)
		if err != nil {
			t.Fatalf("Load: %v", err)
		}
		return s
	}

	if got := write(t, "storage:\n  model: external_azure\n  provider: STORAGE_ACCOUNT\n").Storage.Model; got != StorageExternalAzure {
		t.Errorf("recorded model = %q, want it kept", got)
	}
	for provider, want := range map[string]string{
		"RUSTFS":          StorageBundled,
		"S3":              StorageExternalS3,
		"STORAGE_ACCOUNT": StorageExternalAzure,
		"SOMETHING_ELSE":  "",
	} {
		if got := write(t, "storage:\n  provider: "+provider+"\n").Storage.Model; got != want {
			t.Errorf("provider %s derived model %q, want %q", provider, got, want)
		}
	}
}

// Round trip: what Save writes, Load reads back.
func TestStorageModelSurvivesASave(t *testing.T) {
	path := filepath.Join(t.TempDir(), "kumoss.yaml")
	s := &State{Storage: Storage{Model: StorageExternalS3, Provider: "S3"}}
	if err := Save(path, s); err != nil {
		t.Fatal(err)
	}
	back, err := Load(path)
	if err != nil {
		t.Fatal(err)
	}
	if back.Storage.Model != StorageExternalS3 {
		t.Errorf("model after a round trip = %q", back.Storage.Model)
	}
}

// The commit author is config.yaml's, not kumoss.yaml's. Recording a copy
// would be a second answer to the same question, and a load would write it
// back over the file — including over an author edited there by hand.
func TestAuthorIsNotPersisted(t *testing.T) {
	path := filepath.Join(t.TempDir(), "kumoss.yaml")
	s := &State{
		SchemaVersion: 1,
		Git:           Git{Provider: "GITHUB", AuthorName: "Kumoss", AuthorEmail: "kumoss@noreply.invalid"},
	}
	if err := Save(path, s); err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	for _, gone := range []string{"author_name", "author_email", "Kumoss", "kumoss@noreply.invalid"} {
		if strings.Contains(string(raw), gone) {
			t.Errorf("kumoss.yaml carries %q:\n%s", gone, raw)
		}
	}
	// The provider beside them is still recorded: that one the wizard asks.
	if !strings.Contains(string(raw), "provider: GITHUB") {
		t.Errorf("kumoss.yaml lost the git provider:\n%s", raw)
	}
}

// A file written before the author was dropped loads without it, so the next
// render leaves config.yaml's own author alone and the next save drops the
// two keys for good.
func TestLoadIgnoresARecordedAuthor(t *testing.T) {
	path := filepath.Join(t.TempDir(), "kumoss.yaml")
	body := "schema_version: 1\ngit:\n  provider: GITLAB\n  author_name: Bot\n  author_email: bot@example.invalid\n"
	if err := os.WriteFile(path, []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
	s, err := Load(path)
	if err != nil {
		t.Fatal(err)
	}
	if s.Git.AuthorName != "" || s.Git.AuthorEmail != "" {
		t.Errorf("author = %q <%q>, want it left to config.yaml", s.Git.AuthorName, s.Git.AuthorEmail)
	}
	if s.Git.Provider != "GITLAB" {
		t.Errorf("provider = %q, want it read", s.Git.Provider)
	}
}
