// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import React, { useEffect, useState } from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, screen } from "@testing-library/react";
import { Routes, Route, Outlet, useLocation } from "react-router-dom";
import { renderWithProviders } from "@/test/render";
import { useSession } from "@/contexts/SessionContext";
import { useMode } from "@/contexts/ModeContext";
import { MODE } from "@/types/ui";
import type { SessionOutcome } from "@/services/workflows/session_outcome";
import type { SessionDetail } from "@/types/api";
import PlanningRoute, { modeForOperation } from "./PlanningRoute";

interface WatchOptions {
  isApply?: boolean;
  onOutcome: (outcome: SessionOutcome) => void;
  onUnavailable: (message: string) => void;
  onSession?: (detail: SessionDetail) => void;
}

const mockUseSessionProgress = vi.fn<(id: string, opts: WatchOptions) => void>();
vi.mock("@/hooks/useSessionProgress", () => ({
  useSessionProgress: (id: string, opts: WatchOptions) => mockUseSessionProgress(id, opts),
}));

const mockHandleOutcome = vi.fn();
vi.mock("@/hooks/useWizardTerraform", () => ({
  useWizardTerraform: () => ({ handleOutcome: mockHandleOutcome }),
}));

vi.mock("../PipelineSteps/PipelineSteps", () => ({
  default: () => <div data-testid="pipeline-steps" />,
}));

type TerraformState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "started"; sessionId: string; isApply: boolean }
  | { status: "error"; message: string };

let terraformState: TerraformState = { status: "idle" };

function LayoutStub() {
  const context = {
    view: "planning" as const,
    isSplitView: false,
    handleContactTeam: vi.fn(),
    wizard: { terraformState },
  };
  return <Outlet context={context} />;
}

/** Surfaces the URL, its state, and the session/mode/PR context. */
function Probe() {
  const { pathname, state } = useLocation();
  const { session, prDetails } = useSession();
  const { mode } = useMode();
  return (
    <div
      data-testid="probe"
      data-path={pathname}
      data-state={JSON.stringify(state)}
      data-session={session.uuid ?? ""}
      data-pr={JSON.stringify(prDetails)}
      data-mode={mode}
    />
  );
}

/** Loads a session into context before the route mounts. */
function SessionGate({ uuid, children }: { uuid?: string; children: React.ReactNode }) {
  const { updateSession, updatePrDetails } = useSession();
  const [ready, setReady] = useState(!uuid);
  useEffect(() => {
    if (!uuid) return;
    updateSession({ uuid });
    updatePrDetails({ number: 7, url: "https://git.example.com/pr/7", merged: true });
    setReady(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, before the route mounts
  }, []);
  return ready ? <>{children}</> : null;
}

function renderAt(
  entry: string | { pathname: string; state: unknown },
  opts: { loaded?: string } = {},
) {
  return renderWithProviders(
    <SessionGate uuid={opts.loaded}>
      <Probe />
      <Routes>
        <Route element={<LayoutStub />}>
          <Route path="/home" element={<div>wizard</div>} />
          <Route path="/home/planning" element={<PlanningRoute />} />
          <Route path="/home/planning/:sessionId" element={<PlanningRoute />} />
        </Route>
      </Routes>
    </SessionGate>,
    { withNotifications: true, routerProps: { initialEntries: [entry] } },
  );
}

const probe = () => screen.getByTestId("probe").dataset;
const watchOptions = () => mockUseSessionProgress.mock.lastCall![1];

function results(uuid: string, prs: { number: number; url: string }[] = []): SessionOutcome {
  return {
    kind: "results",
    detail: {
      uuid,
      operation: "generate",
      rounds: [{ pull_requests: prs.map((p) => ({ provider: "GITHUB", ...p })) }],
    },
    round: {},
    report: null,
    compliance: null,
    code: "",
  } as unknown as SessionOutcome;
}

describe("PlanningRoute", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    terraformState = { status: "idle" };
  });

  it("watches the session named by the URL — a reload or a second tab needs nothing else", () => {
    renderAt("/home/planning/sess-1");

    expect(screen.getByTestId("pipeline-steps")).toBeInTheDocument();
    expect(mockUseSessionProgress).toHaveBeenCalledWith(
      "sess-1",
      expect.objectContaining({ isApply: undefined }),
    );
  });

  it("passes on the starter's word that the run is an apply", () => {
    renderAt({ pathname: "/home/planning/sess-1", state: { isApply: true } });

    expect(watchOptions().isApply).toBe(true);
  });

  it("shows the checklist while the run is being started", () => {
    terraformState = { status: "loading" };
    renderAt("/home/planning");

    expect(probe().path).toBe("/home/planning");
    expect(screen.getByTestId("pipeline-steps")).toBeInTheDocument();
    expect(mockUseSessionProgress).not.toHaveBeenCalled();
  });

  it("moves on to the session's own URL once the run is accepted", () => {
    terraformState = { status: "started", sessionId: "sess-9", isApply: true };
    renderAt("/home/planning");

    expect(probe().path).toBe("/home/planning/sess-9");
    expect(JSON.parse(probe().state ?? "null")).toEqual({ isApply: true });
    expect(mockUseSessionProgress).toHaveBeenCalledWith(
      "sess-9",
      expect.objectContaining({ isApply: true }),
    );
  });

  it("with no session and nothing being started, goes home", () => {
    renderAt("/home/planning");

    expect(probe().path).toBe("/home");
  });

  describe("outcomes", () => {
    it("a session that can't be watched goes home with the reason, touching no session", async () => {
      renderAt("/home/planning/bad", { loaded: "sess-other" });

      act(() => { watchOptions().onUnavailable("Session not found"); });

      expect(probe().path).toBe("/home");
      expect(probe().session).toBe("sess-other");
      expect(await screen.findByText("Session not found")).toBeInTheDocument();
      expect(mockHandleOutcome).not.toHaveBeenCalled();
    });

    it("a failed run of a session this tab doesn't hold leaves the held one alone", () => {
      renderAt("/home/planning/sess-1", { loaded: "sess-other" });

      act(() => {
        watchOptions().onOutcome({ kind: "failed", detail: null, message: "boom" });
      });

      expect(mockHandleOutcome).not.toHaveBeenCalled();
      expect(probe().path).toBe("/home");
      expect(probe().session).toBe("sess-other");
    });

    it("a failed run of the session this tab holds goes through the usual handling", () => {
      renderAt("/home/planning/sess-1", { loaded: "sess-1" });
      const failed: SessionOutcome = { kind: "failed", detail: null, message: "boom" };

      act(() => { watchOptions().onOutcome(failed); });

      expect(mockHandleOutcome).toHaveBeenCalledWith(failed);
    });

    it("rebuilds the PR state of a session picked up from the URL", () => {
      renderAt("/home/planning/sess-1");
      const outcome = results("sess-1", [{ number: 42, url: "https://git.example.com/pr/42" }]);

      act(() => { watchOptions().onOutcome(outcome); });

      expect(JSON.parse(probe().pr ?? "{}")).toEqual({
        number: 42,
        url: "https://git.example.com/pr/42",
      });
      expect(mockHandleOutcome).toHaveBeenCalledWith(outcome);
    });

    it("drops another session's PR state", () => {
      renderAt("/home/planning/sess-1", { loaded: "sess-other" });

      act(() => { watchOptions().onOutcome(results("sess-1")); });

      expect(JSON.parse(probe().pr ?? "{}")).toEqual({});
    });

    it("keeps this tab's PR state for the session it holds", () => {
      renderAt("/home/planning/sess-1", { loaded: "sess-1" });

      act(() => { watchOptions().onOutcome(results("sess-1")); });

      expect(JSON.parse(probe().pr ?? "{}")).toEqual({
        number: 7,
        url: "https://git.example.com/pr/7",
        merged: true,
      });
    });
  });

  it("follows the session's mode, e.g. a drift session reloaded in a new tab", () => {
    renderAt("/home/planning/sess-1");
    expect(probe().mode).toBe(MODE.GENERATE);

    act(() => {
      watchOptions().onSession!({ operation: "drift" } as SessionDetail);
    });

    expect(probe().mode).toBe(MODE.DRIFT);
  });
});

describe("modeForOperation", () => {
  it.each([
    ["generate", MODE.DRIFT, MODE.GENERATE],
    ["drift", MODE.GENERATE, MODE.DRIFT],
    ["drift", MODE.PARTIAL_DRIFT, MODE.PARTIAL_DRIFT],
    ["drift", MODE.PARTIAL_IMPORT, MODE.DRIFT],
    ["import", MODE.GENERATE, MODE.IMPORT],
    ["import", MODE.PARTIAL_IMPORT, MODE.PARTIAL_IMPORT],
  ] as const)("%s with current %s → %s", (operation, current, expected) => {
    expect(modeForOperation(operation, current)).toBe(expected);
  });
});
