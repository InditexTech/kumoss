// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from "vitest";
import { blendShapes, haloShape } from "./haloShapes";
import type { HaloShape } from "@/types/ui";

const SHAPES: HaloShape[] = ["scan", "weave", "verify", "reconcile", "apply", "settle", "done"];
const SAMPLES = Array.from({ length: 101 }, (_, i) => i / 100);
const TIMES = [0, 0.37, 1.9, 12.5, 600];

describe("haloShape", () => {
  it.each(SHAPES)("%s stays finite and inside the unit box", (shape) => {
    const fn = haloShape(shape);
    for (const t of TIMES) {
      for (const u of SAMPLES) {
        const [x, y] = fn(u, t);
        expect(Number.isFinite(x) && Number.isFinite(y)).toBe(true);
        expect(Math.abs(x)).toBeLessThanOrEqual(1);
        expect(Math.abs(y)).toBeLessThanOrEqual(1);
      }
    }
  });

  it.each(["scan", "weave", "verify", "reconcile", "apply", "settle"] as HaloShape[])(
    "%s is a closed loop",
    (shape) => {
      const fn = haloShape(shape);
      const [ax, ay] = fn(0, 3);
      const [bx, by] = fn(1, 3);
      expect(Math.hypot(ax - bx, ay - by)).toBeLessThan(1e-9);
    },
  );

  it("moves over time, except for the near-static check", () => {
    const [ax, ay] = haloShape("weave")(0.5, 0);
    const [bx, by] = haloShape("weave")(0.5, 0.5);
    expect(Math.hypot(ax - bx, ay - by)).toBeGreaterThan(0.01);
  });
});

describe("blendShapes", () => {
  it("returns each end at p = 0 and p = 1", () => {
    const from = haloShape("scan");
    const to = haloShape("done");
    expect(blendShapes(from, to, 0)(0.3, 2)).toEqual(from(0.3, 2));
    expect(blendShapes(from, to, 1)(0.3, 2)).toEqual(to(0.3, 2));
  });

  it("interpolates linearly in between", () => {
    const from = haloShape("settle");
    const to = haloShape("verify");
    const [ax, ay] = from(0.6, 1);
    const [bx, by] = to(0.6, 1);
    const [mx, my] = blendShapes(from, to, 0.5)(0.6, 1);
    expect(mx).toBeCloseTo((ax + bx) / 2);
    expect(my).toBeCloseTo((ay + by) / 2);
  });
});
