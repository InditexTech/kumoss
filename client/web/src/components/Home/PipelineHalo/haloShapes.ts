// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import type { HaloShape } from "@/types/ui";

/** A point in unit space: the halo fits in [-1, 1] on both axes, y down. */
export type HaloPoint = readonly [number, number];

/** A live shape: where the point at `u` ∈ [0, 1] sits at time `t` (s). */
export type HaloShapeFn = (u: number, t: number) => HaloPoint;

function polar(r: number, angle: number, squash = 1): HaloPoint {
  return [r * Math.cos(angle), r * Math.sin(angle) * squash];
}

/** Wobbly loop turning slowly, like the standby clip: reading the input. */
function scan(u: number, t: number): HaloPoint {
  const a = u * 2 * Math.PI;
  const r =
    0.8 * (1 + 0.07 * Math.sin(2 * a + 0.9 * t) + 0.05 * Math.sin(3 * a - 1.3 * t));
  return polar(r, a + 0.35 * t, 0.96);
}

/**
 * Four loops swirling around the centre, spirograph-style (a hypotrochoid
 * with a travelling phase): pieces of code being woven together.
 */
function weave(u: number, t: number): HaloPoint {
  const a = u * 2 * Math.PI;
  const swirl = 3 * a + 1.4 * t;
  return [
    0.8 * (0.75 * Math.cos(a) + 0.42 * Math.cos(swirl)),
    0.8 * (0.75 * Math.sin(a) - 0.42 * Math.sin(swirl)),
  ];
}

/** Infinity ribbon tilting in 3D, like the loading clip: running checks. */
function verify(u: number, t: number): HaloPoint {
  const a = u * 2 * Math.PI;
  const d = 1 + Math.sin(a) ** 2;
  const x = (0.92 * Math.cos(a)) / d;
  const y = (0.92 * Math.sin(a) * Math.cos(a)) / d;
  const z = 0.14 * Math.sin(a);
  const yaw = 0.3 * Math.sin(0.8 * t);
  const tilt = 0.95 + 0.25 * Math.sin(0.9 * t + 1);
  const xr = x * Math.cos(yaw) + z * Math.sin(yaw);
  const zr = -x * Math.sin(yaw) + z * Math.cos(yaw);
  return [xr, y * Math.cos(tilt) - zr * Math.sin(tilt)];
}

/**
 * Two concentric rings traced by one line that drift apart and pull back
 * into a single loop: the code and the deployed state converging.
 */
function reconcile(u: number, t: number): HaloPoint {
  const a = u * 4 * Math.PI;
  const gap = 0.2 + 0.16 * Math.sin(1.1 * t);
  const inner = Math.sin(a / 4) ** 2;
  const r = 0.8 * (1 - gap * inner);
  const shift = 0.12 * gap * inner;
  const [x, y] = polar(r, a + 0.3 * t, 0.97);
  return [x + shift, y];
}

/** Three-lobed ring spinning with intent: changes being pushed. */
function apply(u: number, t: number): HaloPoint {
  const a = u * 2 * Math.PI;
  const r =
    0.76 * (1 + 0.1 * Math.sin(3 * a - 2.4 * t) + 0.04 * Math.sin(5 * a + 1.7 * t));
  return polar(r, a + 0.6 * t);
}

/** Near-circle breathing slowly: wrapping up. */
function settle(u: number, t: number): HaloPoint {
  const a = u * 2 * Math.PI;
  const r =
    0.74 * (1 + 0.025 * Math.sin(2 * a + 0.8 * t)) * (1 + 0.03 * Math.sin(1.6 * t));
  return polar(r, a - 0.2 * t);
}

/** The line drawn out into a check mark, with a faint idle float. */
function done(u: number, t: number): HaloPoint {
  const start: HaloPoint = [-0.46, 0.02];
  const corner: HaloPoint = [-0.12, 0.36];
  const end: HaloPoint = [0.5, -0.32];
  const first = Math.hypot(corner[0] - start[0], corner[1] - start[1]);
  const second = Math.hypot(end[0] - corner[0], end[1] - corner[1]);
  const along = u * (first + second);
  const [from, to, f] =
    along <= first
      ? [start, corner, along / first]
      : [corner, end, (along - first) / second];
  const float = 0.015 * Math.sin(1.4 * t);
  return [from[0] + (to[0] - from[0]) * f, from[1] + (to[1] - from[1]) * f + float];
}

export function haloShape(shape: HaloShape): HaloShapeFn {
  switch (shape) {
    case "scan":
      return scan;
    case "weave":
      return weave;
    case "verify":
      return verify;
    case "reconcile":
      return reconcile;
    case "apply":
      return apply;
    case "settle":
      return settle;
    case "done":
      return done;
  }
}

/** Cross-fade two live shapes point by point: `p` = 0 is `from`, 1 is `to`. */
export function blendShapes(from: HaloShapeFn, to: HaloShapeFn, p: number): HaloShapeFn {
  return (u, t) => {
    const [ax, ay] = from(u, t);
    const [bx, by] = to(u, t);
    return [ax + (bx - ax) * p, ay + (by - ay) * p];
  };
}
