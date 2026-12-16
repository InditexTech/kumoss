// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from "vitest";
import { act, screen, within } from "@testing-library/react";
import { useEffect } from "react";
import { renderWithProviders } from "@/test/render";
import { useAssistantMsg } from "@/contexts/AssistantMsgContext";
import { useMode } from "@/contexts/ModeContext";
import { STRINGS } from "@/constants/strings";
import { PHASE } from "@/types/ui";
import type { AssistantMsgState, Mode, StateSetter } from "@/types/ui";
import PipelineSteps from "./PipelineSteps";

let setState: StateSetter<AssistantMsgState>;

function Harness({ mode = "generate", apply = false }: { mode?: Mode; apply?: boolean }) {
  const { setAssistantMsgState } = useAssistantMsg();
  const { setMode } = useMode();
  setState = setAssistantMsgState;
  useEffect(() => {
    setMode(mode);
    setAssistantMsgState((p) => ({ ...p, sseStatus: "", msg: "", isApplyMode: apply }));
  }, [mode, apply, setMode, setAssistantMsgState]);
  return <PipelineSteps />;
}

function emit(sseStatus: string, msg = "") {
  act(() => setState((p) => ({ ...p, sseStatus, msg })));
}

function renderSteps(props?: { mode?: Mode; apply?: boolean }) {
  renderWithProviders(<Harness {...props} />, { withAssistantMsg: true });
  return screen.getByRole("list", { name: STRINGS.pipelineSteps.listLabel });
}

const activeRow = () =>
  screen.getAllByRole("listitem").find((li) => li.getAttribute("aria-current") === "step");

describe("PipelineSteps", () => {
  it("renders the generate checklist with the first step active", () => {
    const list = renderSteps();
    const rows = within(list).getAllByRole("listitem");
    expect(rows.map((r) => r.textContent)).toEqual([
      expect.stringContaining(STRINGS.pipelineSteps.analyzing),
      expect.stringContaining(STRINGS.pipelineSteps.generating),
      expect.stringContaining(STRINGS.pipelineSteps.validatingPlan),
      expect.stringContaining(STRINGS.pipelineSteps.checkingDrift),
      expect.stringContaining(STRINGS.pipelineSteps.report),
    ]);
    expect(activeRow()).toHaveTextContent(STRINGS.pipelineSteps.analyzing);
  });

  it("shows the live detail only under the active step", () => {
    renderSteps();
    emit("GENERATING", "Drafting the storage account.");
    expect(activeRow()).toHaveTextContent(STRINGS.pipelineSteps.generating);
    expect(screen.getAllByText("Drafting the storage account.")).toHaveLength(1);
    expect(activeRow()).toHaveTextContent("Drafting the storage account.");
  });

  it("shows an attempt pill when generation retries", () => {
    renderSteps();
    emit("GENERATING");
    emit("VALIDATING");
    expect(screen.queryByText(new RegExp(STRINGS.pipelineSteps.attempt))).not.toBeInTheDocument();
    emit("GENERATING");
    expect(activeRow()).toHaveTextContent(STRINGS.pipelineSteps.validatingPlan);
    expect(activeRow()).toHaveTextContent(`${STRINGS.pipelineSteps.attempt} 2`);
  });

  it("marks every step done once the round completes", () => {
    renderSteps();
    emit("REPORT");
    act(() => setState((p) => ({ ...p, sseStatus: "COMPLETED", pipelineStep: PHASE.COMPLETE })));
    expect(activeRow()).toBeUndefined();
  });

  it("uses the drift checklist in drift mode", () => {
    renderSteps({ mode: "drift" });
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByText(STRINGS.pipelineSteps.reconcilingDrift)).toBeInTheDocument();
  });

  it("uses the apply checklist for apply rounds", () => {
    renderSteps({ apply: true });
    emit("APPLY");
    expect(activeRow()).toHaveTextContent(STRINGS.pipelineSteps.applying);
  });
});
