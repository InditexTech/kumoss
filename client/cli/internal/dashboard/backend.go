// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

// Package dashboard is the full-screen view bare `kumoss` opens on a
// terminal: the stack's live status, its logs, doctor and the configuration,
// with the actions the CLI offers one command at a time.
package dashboard

import (
	"context"
	"fmt"
	"io"
	"os"
	"os/exec"

	"github.com/InditexTech/kumoss/client/cli/internal/docker"
	"github.com/InditexTech/kumoss/client/cli/internal/home"
	"github.com/InditexTech/kumoss/client/cli/internal/pipeline"
)

// Action is something the dashboard can do to the stack.
type Action string

const (
	ActionStart    Action = "start"
	ActionStop     Action = "stop"
	ActionRestart  Action = "restart"
	ActionRecreate Action = "recreate"
	ActionUp       Action = "up"
	ActionDown     Action = "down"
)

// Backend is everything the dashboard reads and does. The real one talks to
// docker compose; the tests drive the model with a fake.
type Backend interface {
	// Status is the same report `kumoss status` prints.
	Status(ctx context.Context) (*pipeline.StatusReport, error)
	// Doctor is the same report `kumoss doctor` prints.
	Doctor(ctx context.Context) (*pipeline.DoctorReport, error)
	// Do runs an action on the services, or on the whole stack when none is
	// named, writing compose's output to w.
	Do(ctx context.Context, a Action, w io.Writer, services ...string) error
	// Logs streams the logs of a service, or of every one when service is
	// empty, to w until ctx ends.
	Logs(ctx context.Context, w io.Writer, service string) error
	// Sections are the `kumoss config` sections, with what each recreates.
	Sections() []pipeline.Section
	// Command is this CLI with args, for the flows the dashboard hands the
	// terminal to: init and config run exactly as they do from the shell.
	Command(args ...string) *exec.Cmd
	// Home is where the stack lives, for the header.
	Home() string
	// Installed reports whether init has written the home's answers. Without
	// them there is no stack to start, only the wizard to run.
	Installed() bool
}

// logTail is how much history a log stream starts with.
const logTail = 300

// NewBackend is the real backend for the home h.
func NewBackend(h home.Home, source home.Source) Backend {
	return &composeBackend{home: h, source: source}
}

type composeBackend struct {
	home   home.Home
	source home.Source
}

// compose is rebuilt on every call: init may have written the compose files
// since the dashboard opened, and NewCompose only names the files it finds.
func (b *composeBackend) compose() *docker.Compose { return docker.NewCompose(b.home) }

func (b *composeBackend) Status(ctx context.Context) (*pipeline.StatusReport, error) {
	if _, err := os.Stat(b.home.ComposeFile()); err != nil || !b.Installed() {
		// Not installed: an empty report, which the view turns into a hint.
		// A cancelled init leaves the compose file without the .env files it
		// names, and compose would fail on those rather than list nothing.
		return pipeline.CollectStatus(ctx, b.home, nil)
	}
	return pipeline.CollectStatus(ctx, b.home, b.compose())
}

func (b *composeBackend) Doctor(ctx context.Context) (*pipeline.DoctorReport, error) {
	return pipeline.CollectDoctor(ctx, pipeline.DoctorOptions{Home: b.home, Source: b.source})
}

func (b *composeBackend) Do(ctx context.Context, a Action, w io.Writer, services ...string) error {
	// Up and recreate read the generated files afresh, so they get the check
	// kumoss run makes: a missing .env or a drifted answer is named, with its
	// fix, instead of compose failing on it.
	if a == ActionUp || a == ActionRecreate {
		if err := pipeline.Startable(b.home); err != nil {
			return err
		}
	}
	c := b.compose()
	c.SetOutput(w)
	switch a {
	case ActionStart:
		return c.Start(ctx, services...)
	case ActionStop:
		return c.Stop(ctx, services...)
	case ActionRestart:
		return c.Restart(ctx, services...)
	case ActionRecreate:
		return c.Recreate(ctx, services...)
	case ActionUp:
		return c.Up(ctx, false, true)
	case ActionDown:
		return c.Down(ctx, false)
	}
	return fmt.Errorf("unknown action %q", a)
}

func (b *composeBackend) Logs(ctx context.Context, w io.Writer, service string) error {
	var services []string
	if service != "" {
		services = []string{service}
	}
	return b.compose().LogsTo(ctx, w, true, logTail, services...)
}

func (b *composeBackend) Sections() []pipeline.Section { return pipeline.Sections }

func (b *composeBackend) Command(args ...string) *exec.Cmd {
	self, err := os.Executable()
	if err != nil {
		self = os.Args[0]
	}
	return exec.Command(self, args...)
}

func (b *composeBackend) Home() string { return b.home.Root }

func (b *composeBackend) Installed() bool {
	_, err := os.Stat(b.home.StateFile())
	return err == nil
}
