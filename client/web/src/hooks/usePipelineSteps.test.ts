// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from "vitest";
import { advancePipeline } from "@/hooks/usePipelineSteps";
import {
  INITIAL_PIPELINE_PROGRESS,
  PIPELINE_STEPS,
} from "@/constants/pipelineSteps";
import type { PipelineStepDef } from "@/types/ui";

function fold(steps: readonly PipelineStepDef[], statuses: string[]) {
  return statuses.reduce(
    (progress, status) => advancePipeline(progress, status, steps),
    INITIAL_PIPELINE_PROGRESS,
  );
}

describe("advancePipeline", () => {
  const generate = PIPELINE_STEPS.generate;
  const drift = PIPELINE_STEPS.drift;

  it("activates the step that owns the status", () => {
    expect(fold(generate, ["FILTERING", "GENERATING"]).activeIndex).toBe(1);
  });

  it("returns the same object for a repeated status (SSE re-sends on poll)", () => {
    const progress = fold(generate, ["FILTERING", "GENERATING"]);
    expect(advancePipeline(progress, "GENERATING", generate)).toBe(progress);
  });

  it("jumps over statuses the poller never saw", () => {
    expect(fold(generate, ["FILTERING", "VALIDATING"]).activeIndex).toBe(2);
  });

  it("never moves backwards when the backend loops", () => {
    const progress = fold(generate, ["GENERATING", "VALIDATING", "GENERATING"]);
    expect(progress.activeIndex).toBe(2);
  });

  it("counts generation retries on the validate step", () => {
    const progress = fold(generate, [
      "FILTERING",
      "GENERATING",
      "VALIDATING",
      "GENERATING",
      "VALIDATING",
      "GENERATING",
    ]);
    expect(progress).toMatchObject({ activeIndex: 2, attempts: 3 });
  });

  it("resets the attempt count when advancing past the retry step", () => {
    const progress = fold(generate, [
      "GENERATING",
      "VALIDATING",
      "GENERATING",
      "RECONCILING",
    ]);
    expect(progress).toMatchObject({ activeIndex: 3, attempts: 0 });
  });

  it("does not count the first drift fix as a retry", () => {
    const progress = fold(drift, ["FILTERING", "RECONCILING", "GENERATING"]);
    expect(progress).toMatchObject({ activeIndex: 1, attempts: 1 });
  });

  it("counts a validation as the first attempt when the poller missed generation", () => {
    const progress = fold(generate, ["FILTERING", "VALIDATING", "GENERATING"]);
    expect(progress).toMatchObject({ activeIndex: 2, attempts: 2 });
  });

  it("counts drift-fix retries on the generate drift check, starting fresh", () => {
    const progress = fold(generate, [
      "GENERATING",
      "VALIDATING",
      "GENERATING",
      "VALIDATING",
      "RECONCILING",
      "GENERATING",
      "VALIDATING",
      "GENERATING",
    ]);
    expect(progress).toMatchObject({ activeIndex: 3, attempts: 2 });
  });

  it("completes every step on a terminal status", () => {
    const progress = fold(generate, ["FILTERING", "COMPLETED"]);
    expect(progress.activeIndex).toBe(generate.length);
  });

  it("ignores statuses that no step owns", () => {
    const progress = fold(generate, ["FILTERING", "SOMETHING_NEW"]);
    expect(progress).toMatchObject({ activeIndex: 0, status: "SOMETHING_NEW" });
  });
});
