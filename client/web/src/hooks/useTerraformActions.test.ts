// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderHook, act } from "@testing-library/react";
import { createWrapper } from "@/test/render";
import { useAssistantMsg } from "@/contexts/AssistantMsgContext";
import { ApiError } from "@/services/api";
import { PHASE } from "@/types/ui";
import type { TerraformActionParams } from "@/services/workflows/terraform_action";
import { useTerraformActions } from "./use_terraform_actions";

const mockRunWorkflow = vi.fn<
  (params: TerraformActionParams, signal: AbortSignal) => Promise<{ sessionId: string }>
>();

vi.mock("@/services/workflows/terraform_action", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/workflows/terraform_action")>()),
  runTerraformActionWorkflow: (...args: unknown[]) =>
    mockRunWorkflow(...(args as [TerraformActionParams, AbortSignal])),
}));

const generate: TerraformActionParams = {
  repoUri: "https://dev.azure.com/org/repo",
  query: "deploy a VM",
  rootModulePath: "environments/dev",
  mode: "generate",
};

function setup() {
  const wrapper = createWrapper({ withAssistantMsg: true });
  return renderHook(
    () => ({ terraform: useTerraformActions(), msg: useAssistantMsg() }),
    { wrapper },
  );
}

describe("useTerraformActions", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockRunWorkflow.mockResolvedValue({ sessionId: "sess-abc" });
  });

  it("starts idle", () => {
    const { result } = setup();
    expect(result.current.terraform.state).toEqual({ status: "idle" });
  });

  it("is loading while the backend accepts the run", () => {
    mockRunWorkflow.mockReturnValue(new Promise(() => {}));
    const { result } = setup();

    act(() => { void result.current.terraform.run(generate); });

    expect(result.current.terraform.state).toEqual({ status: "loading" });
  });

  it("ends in started with the session id — and never subscribes itself", async () => {
    const { result } = setup();

    await act(async () => { await result.current.terraform.run(generate); });

    expect(result.current.terraform.state).toEqual({
      status: "started",
      sessionId: "sess-abc",
      isApply: false,
    });
    expect(mockRunWorkflow).toHaveBeenCalledWith(generate, expect.any(AbortSignal));
  });

  it("flags an apply so the planning page can pick the apply steps", async () => {
    const { result } = setup();

    await act(async () => {
      await result.current.terraform.run({ kind: "apply", sessionId: "sess-abc" });
    });

    expect(result.current.terraform.state).toMatchObject({ isApply: true });
    expect(result.current.msg.assistantMsgState.isApplyMode).toBe(true);
  });

  it("clears the previous round's progress when a run starts", async () => {
    const { result } = setup();
    act(() => {
      result.current.msg.setAssistantMsgState((prev) => ({
        ...prev,
        pipelineStep: PHASE.COMPLETE,
        sseStatus: "COMPLETED",
        msg: "done",
      }));
    });

    await act(async () => { await result.current.terraform.run(generate); });

    expect(result.current.msg.assistantMsgState).toMatchObject({
      pipelineStep: PHASE.INIT,
      sseStatus: "",
      msg: "",
      isApplyMode: false,
    });
  });

  it("surfaces the backend's reason when the run is refused", async () => {
    mockRunWorkflow.mockRejectedValue(
      new ApiError(409, { detail: "Session is already running" }),
    );
    const { result } = setup();

    await act(async () => { await result.current.terraform.run(generate); });

    expect(result.current.terraform.state).toEqual({
      status: "error",
      message: "Session is already running",
    });
  });

  it("a reset while the call is in flight drops its answer", async () => {
    let accept!: (v: { sessionId: string }) => void;
    mockRunWorkflow.mockReturnValue(new Promise((r) => { accept = r; }));
    const { result } = setup();

    let pending!: Promise<void>;
    act(() => { pending = result.current.terraform.run(generate); });
    act(() => { result.current.terraform.reset(); });
    await act(async () => {
      accept({ sessionId: "sess-abc" });
      await pending;
    });

    expect(result.current.terraform.state).toEqual({ status: "idle" });
  });
});
