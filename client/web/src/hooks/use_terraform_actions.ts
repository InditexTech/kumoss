// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

/**
 * HOOK: useTerraformActions
 *
 * Starts a run: calls the mode-based IaC endpoint (or an apply) and ends
 * in `started` with the session id it runs in. It does not watch the run —
 * that belongs to the /home/planning/:sessionId route (useSessionProgress),
 * so a reload, a second tab or a return visit can pick it up from the URL.
 */

import { useReducer, useRef, useCallback, useEffect } from "react";
import {
  runTerraformActionWorkflow,
  isApplyAction,
  type TerraformActionParams,
} from "@/services/workflows/terraform_action";
import { useAssistantMsg } from "@/contexts/AssistantMsgContext";
import { PHASE } from "@/types/ui";
import { ApiError } from "@/services/api";

// ─── State machine ─────────────────────────────────────────────

type State =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "started"; sessionId: string; isApply: boolean }
  | { status: "error"; message: string };

type Action =
  | { type: "START" }
  | { type: "STARTED"; sessionId: string; isApply: boolean }
  | { type: "ERROR"; message: string }
  | { type: "RESET" };

function reducer(_state: State, action: Action): State {
  switch (action.type) {
    case "START":
      return { status: "loading" };
    case "STARTED":
      return {
        status: "started",
        sessionId: action.sessionId,
        isApply: action.isApply,
      };
    case "ERROR":
      return { status: "error", message: action.message };
    case "RESET":
      return { status: "idle" };
  }
}

function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.detail ?? err.message;
  if (err instanceof Error && err.message) return err.message;
  return "An unexpected error occurred";
}

// ─── The hook ──────────────────────────────────────────────────

export function useTerraformActions() {
  const [state, dispatch] = useReducer(reducer, { status: "idle" });
  const abortRef = useRef<AbortController | null>(null);
  const { setAssistantMsgState } = useAssistantMsg();

  useEffect(() => () => abortRef.current?.abort(), []);

  /**
   * Start the run. Ends in `started` once the backend has accepted it (the
   * round's `started` status is already recorded by then), or in `error`.
   * A run superseded by another, or reset, changes nothing.
   */
  const run = useCallback(
    async (params: TerraformActionParams): Promise<void> => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      dispatch({ type: "START" });
      setAssistantMsgState((prev) => ({
        ...prev,
        pipelineStep: PHASE.INIT,
        // Drop the previous round's status and message so the planning
        // checklist doesn't open on a stale, fully-checked state.
        sseStatus: "",
        msg: "",
        isApplyMode: isApplyAction(params),
      }));

      try {
        const { sessionId } = await runTerraformActionWorkflow(
          params,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        dispatch({
          type: "STARTED",
          sessionId,
          isApply: isApplyAction(params),
        });
      } catch (err) {
        if (controller.signal.aborted) return;
        dispatch({ type: "ERROR", message: errorMessage(err) });
      }
    },
    [setAssistantMsgState],
  );

  const reset = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    dispatch({ type: "RESET" });
  }, []);

  return { state, run, reset } as const;
}
