// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package tui

import (
	"strings"
	"testing"

	"charm.land/huh/v2"

	"github.com/InditexTech/kumoss/client/cli/internal/state"
)

// A field the user may leave blank says so; one the stack needs says that, so
// the form never leaves it to guesswork.
func TestTitledMarksRequiredAndOptional(t *testing.T) {
	if got := titled("API key", false); got != "API key (required)" {
		t.Errorf("required title = %q", got)
	}
	if got := titled("API base", true); got != "API base (optional)" {
		t.Errorf("optional title = %q", got)
	}
}

// The two storage endpoints are different addresses of one store, and the form
// has to say which is which: the first is the core's, the second the browser's.
func TestStorageEndpointDescriptionsExplainTheTwoAddresses(t *testing.T) {
	d := storageDescriptions()
	if !strings.Contains(d[0], "In-cluster") || !strings.Contains(d[0], "writes") {
		t.Errorf("endpoint description = %q", d[0])
	}
	if !strings.Contains(d[1], "Browser-facing") || !strings.Contains(d[1], "signed") {
		t.Errorf("public endpoint description = %q", d[1])
	}
}

// The bundled store's two addresses are known and seeded; a required field the
// form asks must arrive filled, or the wizard cannot leave the step.
func TestBundledStorageSeedsItsAddresses(t *testing.T) {
	m := pickStorage(&state.State{Storage: state.Storage{Model: "bundled"}})
	if m.EndpointURL == "" || m.PublicEndpointURL == "" {
		t.Fatalf("bundled model has no seed: %+v", m)
	}
	if err := required(m.EndpointURL); err != nil {
		t.Error("the seeded endpoint would be rejected by the form")
	}
}

// The webhook is asked for only once notifications are on: with "No" the form
// is one question, and a blank URL never reaches the file.
func TestWebhookHidesUntilNotificationsAreEnabled(t *testing.T) {
	if !notificationsWebhookHidden(&state.State{}) {
		t.Error("webhook visible while notifications are off")
	}
	if notificationsWebhookHidden(&state.State{Notifications: state.Notifications{Enabled: true}}) {
		t.Error("webhook hidden while notifications are on")
	}
}

// The credential fields the provider table calls optional are the ones the form
// marks optional: a divergence would ask for a value a working setup omits.
func TestOptionalCredentialsAreTheOnesMarkedOptional(t *testing.T) {
	for _, p := range llmProviders {
		for _, c := range p.Credentials {
			optional := strings.HasSuffix(titled(c.Title, optionalCredentials[c.Name]), optionalTitle)
			if optional != optionalCredentials[c.Name] {
				t.Errorf("%s (%s) marked optional=%v", c.Name, p.Name, optional)
			}
		}
	}
}

// The provider pick is a multi-select capped at two: one vendor for both roles,
// or two to split them. Zero is refused before any credential form opens.
func TestProviderOptionsCapAtTwo(t *testing.T) {
	if providerLimit != 2 {
		t.Errorf("providerLimit = %d, want 2", providerLimit)
	}
}

// A required credential cannot be submitted blank; the optional ones can.
func TestRequiredCredentialsRejectBlank(t *testing.T) {
	if err := required("  "); err == nil {
		t.Error("blank passed the required validator")
	}
	if !optionalCredentials["VERTEXAI_CREDENTIALS"] {
		t.Error("VERTEXAI_CREDENTIALS must stay optional: blank means ADC")
	}
}

// The Google Cloud credential is asked over two screens: the method, then the
// one field it needs. huh hides groups and not fields, so the answer the user
// did not pick must be a hidden group of its own.
func TestGCPAsksTheMethodBeforeTheCredential(t *testing.T) {
	s := &state.State{}
	gs := gcpGroups(s)
	if len(gs) != 3 {
		t.Fatalf("gcpGroups = %d groups, want 3", len(gs))
	}
	if gs[0].hidden != nil {
		t.Error("the method select is hidden")
	}
	a := s.Cloud.GCP
	if a.Method != "json" {
		t.Fatalf("default method = %q, want json", a.Method)
	}
	if gs[1].hidden() || !gs[2].hidden() {
		t.Error("the json method shows the wrong field")
	}
	a.Method = "file"
	if !gs[1].hidden() || gs[2].hidden() {
		t.Error("the file method shows the wrong field")
	}
}

// The key file path field shows where gcloud puts the file, so the answer's
// shape is obvious without leaving the wizard.
func TestGCPKeyFileShowsAnExamplePath(t *testing.T) {
	if !strings.Contains(gcpKeyFileExample, "application_default_credentials.json") {
		t.Errorf("example path = %q", gcpKeyFileExample)
	}
}

// Both credential screens are bound to the same struct, so the answer to the
// method that was abandoned has to be dropped: the renderer prefers inline
// JSON and would otherwise ignore the key file the user moved to.
func TestCloudCommitKeepsOnlyTheChosenGCPCredential(t *testing.T) {
	w := &Wizard{}

	s := &state.State{}
	s.Cloud.GCP = &state.GCPAuth{Method: "file", KeyFile: "/keys/sa.json", InlineJSON: `{"type":"service_account"}`}
	_, commit := w.cloudStep(s)
	commit()
	if s.Cloud.GCP.InlineJSON != "" || s.Cloud.GCP.KeyFile != "/keys/sa.json" {
		t.Errorf("file method kept %+v", s.Cloud.GCP)
	}

	s = &state.State{}
	s.Cloud.GCP = &state.GCPAuth{Method: "json", KeyFile: "/keys/sa.json", InlineJSON: "{\n  \"type\": \"service_account\"\n}"}
	_, commit = w.cloudStep(s)
	commit()
	if s.Cloud.GCP.KeyFile != "" {
		t.Errorf("json method kept the key file %q", s.Cloud.GCP.KeyFile)
	}
	if got := s.Cloud.GCP.InlineJSON; got != `{"type":"service_account"}` {
		t.Errorf("inline key stored as %q, want it compacted", got)
	}
}

// The profile name is what the named-profile method authenticates with: blank
// mounts no ~/.aws and writes no file paths, so the engine would fall back to
// the container's empty credential chain. It stays optional for static keys,
// where the field is on screen but unused.
func TestAWSProfileNameIsRequiredForTheProfileMethod(t *testing.T) {
	a := &state.AWSAuth{Method: "profile"}
	if err := awsProfileName(a, "  "); err == nil {
		t.Error("a blank profile name passed for the named-profile method")
	}
	if err := awsProfileName(a, "prod"); err != nil {
		t.Errorf("a named profile was refused: %v", err)
	}
	a.Method = "static"
	if err := awsProfileName(a, ""); err != nil {
		t.Errorf("blank refused while static keys are the method: %v", err)
	}
	// The title has to say which it is, or the form asks for a value it then
	// refuses to skip.
	if got := titled("Profile name", a.Method != "profile"); !strings.HasSuffix(got, optionalTitle) {
		t.Errorf("static title = %q, want it optional", got)
	}
	a.Method = "profile"
	if got := titled("Profile name", a.Method != "profile"); !strings.Contains(got, "required") {
		t.Errorf("profile title = %q, want it required", got)
	}
}

// The static keys are the other half of the same screen: the named-profile
// method writes none of them, so demanding them would block a setup that
// authenticates entirely from the mounted ~/.aws.
func TestAWSStaticKeysAreRequiredOnlyForTheStaticMethod(t *testing.T) {
	a := &state.AWSAuth{Method: "static"}
	if err := awsStaticKey(a, ""); err == nil {
		t.Error("a blank access key passed for the static method")
	}
	if err := awsStaticKey(a, "AKIA"); err != nil {
		t.Errorf("an access key was refused: %v", err)
	}
	if got := titled("Access key id", a.Method == "profile"); !strings.Contains(got, "required") {
		t.Errorf("static title = %q, want it required", got)
	}

	a.Method = "profile"
	if err := awsStaticKey(a, ""); err != nil {
		t.Errorf("blank refused while a named profile is the method: %v", err)
	}
	if got := titled("Access key id", a.Method == "profile"); !strings.HasSuffix(got, optionalTitle) {
		t.Errorf("profile title = %q, want it optional", got)
	}
}

// The named-profile method is hidden for now: its most common shape, an SSO
// profile, cannot resolve its token cache through the mount. The form asks for
// the static keys directly, and converts a method recorded before the option
// was switched off.
func TestAWSOffersStaticKeysOnly(t *testing.T) {
	if awsProfileMethod {
		t.Skip("the named-profile method is on again")
	}
	s := &state.State{}
	s.Cloud.AWS = &state.AWSAuth{Method: "profile", Profile: "corp"}

	g := awsGroup(s)

	if got := s.Cloud.AWS.Method; got != "static" {
		t.Errorf("method = %q, want it forced to static", got)
	}
	for _, f := range g.fields {
		if _, ok := f.(*huh.Select[string]); ok {
			t.Error("the method select is still on screen")
		}
	}
	if len(g.fields) != 3 {
		t.Errorf("fields = %d, want the two keys and the region", len(g.fields))
	}
	// The answer is kept, not dropped: the option is hidden, not removed.
	if s.Cloud.AWS.Profile != "corp" {
		t.Errorf("profile name = %q, want it kept", s.Cloud.AWS.Profile)
	}
	// And the keys the only method writes are demanded.
	if err := awsStaticKey(s.Cloud.AWS, ""); err == nil {
		t.Error("a blank access key passed")
	}
}

// An access key id is an identifier, not a secret — secretByName says so for
// the LLM and storage tables, and the cloud form has to agree. Masking it
// hides the one field a typo is caught in.
func TestAWSMasksTheSecretKeyOnly(t *testing.T) {
	s := &state.State{}
	s.Cloud.AWS = &state.AWSAuth{AccessKey: "AKIAEXAMPLEKEYID", SecretKey: "s3cretaccesskey"}
	fields := awsGroup(s).fields
	if len(fields) < 2 {
		t.Fatalf("fields = %d, want the key pair", len(fields))
	}
	if !strings.Contains(fields[0].View(), "AKIAEXAMPLEKEYID") {
		t.Error("the access key id is masked")
	}
	if strings.Contains(fields[1].View(), "s3cretaccesskey") {
		t.Error("the secret access key is shown")
	}
}
