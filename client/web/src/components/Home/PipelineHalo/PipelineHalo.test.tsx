// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render } from "@testing-library/react";
import { PIPELINE_HALO } from "@/constants/pipelineSteps";
import PipelineHalo from "./PipelineHalo";

function fakeContext() {
  return {
    clearRect: vi.fn(),
    beginPath: vi.fn(),
    moveTo: vi.fn(),
    lineTo: vi.fn(),
    stroke: vi.fn(),
    setTransform: vi.fn(),
    strokeStyle: "",
    lineWidth: 0,
    lineCap: "",
    lineJoin: "",
    globalAlpha: 1,
  };
}

describe("PipelineHalo", () => {
  let ctx: ReturnType<typeof fakeContext>;
  let frames: FrameRequestCallback[];
  let now: number;

  const step = (ms: number) => {
    now += ms;
    const pending = frames;
    frames = [];
    pending.forEach((cb) => cb(now));
  };

  beforeEach(() => {
    ctx = fakeContext();
    frames = [];
    now = 1000;
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
      ctx as unknown as CanvasRenderingContext2D,
    );
    vi.spyOn(performance, "now").mockImplementation(() => now);
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => frames.push(cb));
    vi.stubGlobal("cancelAnimationFrame", vi.fn());
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("draws the line plus its motion trail every frame", () => {
    render(<PipelineHalo shape="scan" attempt={null} completed={0} />);
    step(16);
    expect(ctx.stroke).toHaveBeenCalledTimes(PIPELINE_HALO.ghosts + 1);
    expect(ctx.lineTo).toHaveBeenCalledTimes((PIPELINE_HALO.ghosts + 1) * PIPELINE_HALO.samples);
    expect(frames).toHaveLength(1);
  });

  it("morphs to a new shape and reacts to retries and completed steps", () => {
    const { container, rerender } = render(
      <PipelineHalo shape="scan" attempt={null} completed={0} />,
    );
    step(16);
    rerender(<PipelineHalo shape="verify" attempt={2} completed={1} />);
    step(PIPELINE_HALO.morphMs / 2);
    // A second change mid-morph starts from the in-between line.
    rerender(<PipelineHalo shape="done" attempt={2} completed={2} />);
    step(PIPELINE_HALO.morphMs * 2);
    expect(container.querySelector("[data-shape]")).toHaveAttribute("data-shape", "done");
    expect(ctx.stroke).toHaveBeenCalledTimes(3 * (PIPELINE_HALO.ghosts + 1));
  });

  it("draws a single still line under reduced motion", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduce") }));
    render(<PipelineHalo shape="reconcile" attempt={3} completed={1} />);
    step(16);
    step(16);
    expect(ctx.stroke).toHaveBeenCalledTimes(2);
  });

  it("stops animating when unmounted", () => {
    const { unmount } = render(<PipelineHalo shape="apply" attempt={null} completed={0} />);
    unmount();
    expect(cancelAnimationFrame).toHaveBeenCalled();
  });
});
