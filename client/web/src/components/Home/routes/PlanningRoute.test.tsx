// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen } from "@testing-library/react";
import { Routes, Route, Outlet, useLocation } from "react-router-dom";
import { renderWithProviders } from "@/test/render";
import PlanningRoute from "./PlanningRoute";

const mockUseSessionProgress = vi.fn();
vi.mock("@/hooks/useSessionProgress", () => ({
  useSessionProgress: (...args: unknown[]) => mockUseSessionProgress(...args),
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

function LocationProbe() {
  const { pathname, state } = useLocation();
  return (
    <div data-testid="location" data-state={JSON.stringify(state)}>
      {pathname}
    </div>
  );
}

function renderAt(entry: string | { pathname: string; state: unknown }) {
  return renderWithProviders(
    <>
      <LocationProbe />
      <Routes>
        <Route element={<LayoutStub />}>
          <Route path="/home" element={<div>wizard</div>} />
          <Route path="/home/planning" element={<PlanningRoute />} />
          <Route path="/home/planning/:sessionId" element={<PlanningRoute />} />
        </Route>
      </Routes>
    </>,
    { routerProps: { initialEntries: [entry] } },
  );
}

describe("PlanningRoute", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    terraformState = { status: "idle" };
  });

  it("watches the session named by the URL — a reload or a second tab needs nothing else", () => {
    renderAt("/home/planning/sess-1");

    expect(screen.getByTestId("pipeline-steps")).toBeInTheDocument();
    expect(mockUseSessionProgress).toHaveBeenCalledWith("sess-1", {
      isApply: undefined,
      onOutcome: mockHandleOutcome,
    });
  });

  it("passes on the starter's word that the run is an apply", () => {
    renderAt({ pathname: "/home/planning/sess-1", state: { isApply: true } });

    expect(mockUseSessionProgress).toHaveBeenCalledWith(
      "sess-1",
      expect.objectContaining({ isApply: true }),
    );
  });

  it("shows the checklist while the run is being started", () => {
    terraformState = { status: "loading" };
    renderAt("/home/planning");

    expect(screen.getByTestId("location")).toHaveTextContent("/home/planning");
    expect(screen.getByTestId("pipeline-steps")).toBeInTheDocument();
    expect(mockUseSessionProgress).not.toHaveBeenCalled();
  });

  it("moves on to the session's own URL once the run is accepted", () => {
    terraformState = { status: "started", sessionId: "sess-9", isApply: true };
    renderAt("/home/planning");

    const location = screen.getByTestId("location");
    expect(location).toHaveTextContent("/home/planning/sess-9");
    expect(JSON.parse(location.dataset.state ?? "null")).toEqual({ isApply: true });
    expect(mockUseSessionProgress).toHaveBeenCalledWith(
      "sess-9",
      expect.objectContaining({ isApply: true }),
    );
  });

  it("with no session and nothing being started, goes home", () => {
    renderAt("/home/planning");

    expect(screen.getByTestId("location")).toHaveTextContent(/^\/home$/);
  });
});
