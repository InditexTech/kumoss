// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useState } from "react";
import { useAssistantMsg } from "@/contexts/AssistantMsgContext";
import { useMode } from "@/contexts/ModeContext";
import {
  INITIAL_PIPELINE_PROGRESS,
  PIPELINE_ATTEMPT_STATUS,
  PIPELINE_STEPS,
  PIPELINE_TERMINAL_STATUSES,
  PIPELINE_VALIDATION_STATUS,
} from "@/constants/pipelineSteps";
import { PHASE } from "@/types/ui";
import type {
  HaloShape,
  PipelineProgress,
  PipelineStepDef,
  PipelineStepState,
} from "@/types/ui";

/**
 * Fold one SSE status into the checklist. Steps only move forward: the
 * backend loops back (validate → generate, reconcile → generate), and those
 * loops count as attempts on the current step instead of un-checking rows.
 *
 * Attempts restart on every new step. A validation proves one generation ran
 * even if the poller missed it, and each later generation is one more try.
 */
export function advancePipeline(
  prev: PipelineProgress,
  status: string,
  steps: readonly PipelineStepDef[],
): PipelineProgress {
  if (status === prev.status) return prev;

  if (PIPELINE_TERMINAL_STATUSES.includes(status)) {
    return { ...prev, status, activeIndex: steps.length };
  }

  const index = steps.findIndex((step) => step.statuses.includes(status));
  if (index === -1) return { ...prev, status };

  const activeIndex = Math.max(prev.activeIndex, index);
  let attempts = activeIndex > prev.activeIndex ? 0 : prev.attempts;
  if (status === PIPELINE_ATTEMPT_STATUS) attempts += 1;
  if (status === PIPELINE_VALIDATION_STATUS) attempts = Math.max(attempts, 1);

  return { status, activeIndex, attempts };
}

export function usePipelineSteps() {
  const { assistantMsgState } = useAssistantMsg();
  const { isAnyDriftMode, isAnyImportMode } = useMode();
  const { sseStatus, pipelineStep, isApplyMode, msg } = assistantMsgState;

  const steps: readonly PipelineStepDef[] = isApplyMode
    ? PIPELINE_STEPS.apply
    : isAnyImportMode
      ? PIPELINE_STEPS.import
      : isAnyDriftMode
        ? PIPELINE_STEPS.drift
        : PIPELINE_STEPS.generate;

  const [tracked, setTracked] = useState(() => ({
    steps,
    progress: advancePipeline(INITIAL_PIPELINE_PROGRESS, sseStatus, steps),
  }));

  // Derive during render rather than in an effect: React re-renders
  // immediately with the folded state, so no frame shows a stale step.
  if (tracked.steps !== steps || tracked.progress.status !== sseStatus) {
    const base =
      tracked.steps === steps ? tracked.progress : INITIAL_PIPELINE_PROGRESS;
    setTracked({ steps, progress: advancePipeline(base, sseStatus, steps) });
  }

  const { activeIndex, attempts } = tracked.progress;
  const isComplete =
    pipelineStep === PHASE.COMPLETE || activeIndex >= steps.length;
  const current = isComplete ? steps.length : activeIndex;

  const stateOf = (index: number): PipelineStepState =>
    index < current ? "done" : index === current ? "active" : "pending";

  const activeStep = steps[current];
  const attempt = activeStep?.retries && attempts > 1 ? attempts : null;
  const halo: HaloShape = activeStep?.halo ?? "done";

  return {
    steps,
    stateOf,
    activeIndex: current,
    isComplete,
    attempt,
    halo,
    detail: isComplete ? null : msg || null,
  } as const;
}
