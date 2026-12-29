// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package tui

import (
	"errors"
	"strings"
	"testing"

	"charm.land/huh/v2"
	"github.com/charmbracelet/x/ansi"

	"github.com/InditexTech/kumoss/client/cli/internal/state"
)

// The review shows that a secret is there, never what it is.
func TestSummaryRowsNeverShowASecret(t *testing.T) {
	s := &state.State{
		LLM:     state.LLM{Providers: []string{"anthropic"}, Model: "anthropic/m", Credentials: map[string]string{"ANTHROPIC_API_KEY": "sk-ant-s3kr1t"}},
		Git:     state.Git{Provider: "GITHUB", Token: "ghp_s3kr1t"},
		Storage: state.Storage{Model: "external_s3", Bucket: "b", Credentials: map[string]string{"AWS_SECRET_ACCESS_KEY": "aws-s3kr1t"}},
		Cloud: state.Cloud{
			AWS:   &state.AWSAuth{Method: "static", AccessKey: "AKIA-s3kr1t", SecretKey: "aws-s3kr1t"},
			Azure: &state.AzureAuth{TenantID: "t", ClientSecret: "az-s3kr1t"},
			GCP:   &state.GCPAuth{InlineJSON: `{"s3kr1t":1}`},
		},
		Notifications: state.Notifications{Enabled: true, SlackWebhookURL: "https://hooks.slack.com/s3kr1t"},
	}
	var all []string
	sets := 0
	for _, r := range summaryRows(s) {
		all = append(all, r.section+"/"+r.key+"="+r.value)
		if r.value == isSet {
			sets++
		}
	}
	joined := strings.Join(all, "\n")
	if strings.Contains(joined, "s3kr1t") {
		t.Errorf("a secret reached the review:\n%s", joined)
	}
	// LLM key, Git token, storage key, AWS keys, Azure secret, GCP key, webhook.
	if sets != 7 {
		t.Errorf("%d secrets shown as set, want 7:\n%s", sets, joined)
	}
	if !strings.Contains(joined, "LLM/model=anthropic/m") {
		t.Errorf("a plain answer is missing:\n%s", joined)
	}
}

// Reopening a section runs its forms again and comes back to the review;
// only "write" leaves it.
func TestReviewReopensASectionThenWrites(t *testing.T) {
	w := &Wizard{Review: true}
	git := -1
	for i, sec := range w.wizardSections() {
		if sec.name == "Git" {
			git = i
		}
	}
	choices := []reviewChoice{{section: git}, {write: true}}
	reviews, forms := 0, 0
	w.review = func(*state.State) (reviewChoice, error) {
		c := choices[reviews]
		reviews++
		return c, nil
	}
	w.runForm = func(*stepForm) error {
		forms++
		if w.header() == "" || !strings.Contains(ansi.Strip(w.header()), "Git") {
			t.Errorf("reopened form has no Git header: %q", ansi.Strip(w.header()))
		}
		return nil
	}
	if err := w.reviewLoop(&state.State{}); err != nil {
		t.Fatal(err)
	}
	if reviews != 2 || forms != 1 {
		t.Errorf("reviews=%d forms=%d, want 2 and 1", reviews, forms)
	}
}

// Leaving the review aborts the run: nothing may be written after it.
func TestReviewAbortStopsTheRun(t *testing.T) {
	w := &Wizard{Review: true}
	w.review = func(*state.State) (reviewChoice, error) { return reviewChoice{}, huh.ErrUserAborted }
	if err := w.reviewLoop(&state.State{}); !errors.Is(err, huh.ErrUserAborted) {
		t.Errorf("err = %v, want the abort", err)
	}
}

// The header lights the section being asked and counts it.
func TestHeaderFollowsTheSequence(t *testing.T) {
	w := &Wizard{}
	steps := w.allSteps()
	var headers []string
	w.runForm = func(*stepForm) error {
		headers = append(headers, ansi.Strip(w.header()))
		return errSkip
	}
	_ = w.runSequence(&state.State{}, steps)
	if len(headers) == 0 {
		t.Fatal("no form ran")
	}
	n := len(w.sections)
	if !strings.Contains(headers[0], "1/") {
		t.Errorf("first header = %q", headers[0])
	}
	for _, h := range headers {
		if !strings.Contains(h, "◆ kumoss") || !strings.Contains(h, "/"+string(rune('0'+n))) {
			t.Errorf("header %q does not count %d sections", h, n)
		}
	}
	// A single section, as `kumoss config` asks it, names only itself.
	w.runForm = func(*stepForm) error {
		if h := strings.Join(strings.Fields(ansi.Strip(w.header())), " "); h != "◆ kumoss Git" {
			t.Errorf("config header = %q", h)
		}
		return nil
	}
	_ = w.Git(&state.State{})
	if w.header() != "" {
		t.Error("the header outlived its section")
	}
}
