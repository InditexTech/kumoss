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
    { label: S.analyzing, statuses: ["STARTED", "FILTERING"], halo: "scan" },
    { label: S.generating, statuses: ["GENERATING"], halo: "weave" },
    {
      label: S.validatingPlan,
      statuses: ["VALIDATING"],
      halo: "verify",
      retries: true,
    },
    {
      label: S.checkingDrift,
      statuses: ["RECONCILING"],
      halo: "reconcile",
      retries: true,
    },
    { label: S.report, statuses: ["REPORT"], halo: "settle" },
  ],
  import: [
    { label: S.analyzing, statuses: ["STARTED", "FILTERING"], halo: "scan" },
    { label: S.generating, statuses: ["GENERATING"], halo: "weave" },
    {
      label: S.validatingImport,
      statuses: ["VALIDATING"],
      halo: "verify",
      retries: true,
    },
    {
      label: S.checkingDrift,
      statuses: ["RECONCILING"],
      halo: "reconcile",
      retries: true,
    },
    { label: S.report, statuses: ["REPORT"], halo: "settle" },
  ],
  drift: [
    { label: S.analyzing, statuses: ["STARTED", "FILTERING"], halo: "scan" },
    {
      label: S.reconcilingDrift,
      statuses: ["RECONCILING", "GENERATING", "VALIDATING"],
      halo: "reconcile",
      retries: true,
    },
    { label: S.report, statuses: ["REPORT"], halo: "settle" },
  ],
  apply: [
    { label: S.preparingWorkspace, statuses: ["STARTED"], halo: "scan" },
    { label: S.applying, statuses: ["APPLY"], halo: "apply" },
    { label: S.report, statuses: ["REPORT"], halo: "settle" },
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

/** Seeing this status proves at least one generation attempt ran. */
export const PIPELINE_VALIDATION_STATUS = "VALIDATING";

export const INITIAL_PIPELINE_PROGRESS: PipelineProgress = {
  status: "",
  activeIndex: 0,
  attempts: 0,
};

/** Rendering knobs for the planning halo (see PipelineHalo). */
export const PIPELINE_HALO = {
  /** Points sampled along the line; every shape shares them so they can morph. */
  samples: 240,
  /** Duration of the morph between two shapes. */
  morphMs: 900,
  /** Faint trailing copies drawn behind the line to fake motion blur. */
  ghosts: 4,
  /** Time offset between consecutive trailing copies. */
  ghostStepMs: 18,
  /** Stroke width as a fraction of the canvas size (matches the clips). */
  strokeRatio: 0.017,
  /** Seconds for a retry jolt / step pulse to fade out. */
  impulseDecayS: 0.7,
} as const;
