// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { STRINGS } from "@/constants/strings";
import type { PipelineProgress, PipelineStepDef } from "@/types/ui";

const S = STRINGS.pipelineSteps;

/**
 * Planning checklist per operation, in backend emission order. The backend
 * polls only the latest status every few seconds, so a step may never be
 * seen — reaching a later one marks every earlier step done.
 */
export const PIPELINE_STEPS = {
  generate: [
    { label: S.analyzing, statuses: ["STARTED", "FILTERING"] },
    { label: S.generating, statuses: ["GENERATING"] },
    { label: S.validatingPlan, statuses: ["VALIDATING"], retries: true },
    { label: S.checkingDrift, statuses: ["RECONCILING"] },
    { label: S.report, statuses: ["REPORT"] },
  ],
  import: [
    { label: S.analyzing, statuses: ["STARTED", "FILTERING"] },
    { label: S.generating, statuses: ["GENERATING"] },
    { label: S.validatingImport, statuses: ["VALIDATING"], retries: true },
    { label: S.checkingDrift, statuses: ["RECONCILING"] },
    { label: S.report, statuses: ["REPORT"] },
  ],
  drift: [
    { label: S.analyzing, statuses: ["STARTED", "FILTERING"] },
    {
      label: S.reconcilingDrift,
      statuses: ["RECONCILING", "GENERATING", "VALIDATING"],
      retries: true,
    },
    { label: S.report, statuses: ["REPORT"] },
  ],
  apply: [
    { label: S.preparingWorkspace, statuses: ["STARTED"] },
    { label: S.applying, statuses: ["APPLY"] },
    { label: S.report, statuses: ["REPORT"] },
  ],
} as const satisfies Record<string, readonly PipelineStepDef[]>;

/** Statuses that close a round: every step is done. */
export const PIPELINE_TERMINAL_STATUSES: readonly string[] = [
  "COMPLETED",
  "UNCOMPLETED",
  "APPLIED",
];

/** Each new entry into this status is a fresh generation attempt. */
export const PIPELINE_ATTEMPT_STATUS = "GENERATING";

export const INITIAL_PIPELINE_PROGRESS: PipelineProgress = {
  status: "",
  activeIndex: 0,
  attempts: 0,
};
