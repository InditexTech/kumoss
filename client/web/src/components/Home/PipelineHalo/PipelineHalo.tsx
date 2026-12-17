// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useRef } from "react";
import classNames from "classnames";
import { PIPELINE_HALO } from "@/constants/pipelineSteps";
import type { HaloShape } from "@/types/ui";
import { blendShapes, haloShape } from "./haloShapes";
import type { HaloShapeFn } from "./haloShapes";
import styles from "./PipelineHalo.module.css";

interface PipelineHaloProps {
  shape: HaloShape;
  /** Current retry attempt; each increase jolts the line. */
  attempt: number | null;
  /** Steps completed so far; each increase pulses the line. */
  completed: number;
  className?: string;
}

interface HaloMotion {
  shape: HaloShape;
  from: HaloShapeFn;
  to: HaloShapeFn;
  morphStart: number;
  joltAt: number;
  pulseAt: number;
}

function easeInOutCubic(x: number) {
  return x < 0.5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2;
}

function morphProgress(motion: HaloMotion, now: number, instant: boolean) {
  if (instant) return 1;
  return easeInOutCubic(
    Math.min(1, Math.max(0, (now - motion.morphStart) / PIPELINE_HALO.morphMs)),
  );
}

/** Exponential fade from 1 at `since` down to 0. */
function impulse(since: number, now: number) {
  if (!Number.isFinite(since)) return 0;
  return Math.exp(-(now - since) / 1000 / PIPELINE_HALO.impulseDecayS);
}

/**
 * The assistant halo redrawn live: one stroke that morphs into a different
 * shape for each kind of pipeline work, in the style of the Lottie clips
 * (a single brand-blue line with a soft motion trail).
 */
export default function PipelineHalo({
  shape,
  attempt,
  completed,
  className,
}: PipelineHaloProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const motionRef = useRef<HaloMotion>({
    shape,
    from: haloShape(shape),
    to: haloShape(shape),
    morphStart: -Infinity,
    joltAt: -Infinity,
    pulseAt: -Infinity,
  });

  useEffect(() => {
    const motion = motionRef.current;
    if (motion.shape === shape) return;
    const now = performance.now();
    // Morph from wherever the line is right now, even mid-morph.
    motion.from = blendShapes(motion.from, motion.to, morphProgress(motion, now, false));
    motion.to = haloShape(shape);
    motion.shape = shape;
    motion.morphStart = now;
  }, [shape]);

  useEffect(() => {
    if (attempt && attempt > 1) motionRef.current.joltAt = performance.now();
  }, [attempt]);

  useEffect(() => {
    if (completed > 0) motionRef.current.pulseAt = performance.now();
  }, [completed]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;

    const reducedMotion = window.matchMedia?.(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    // Live declaration: picks up theme flips without re-running the effect.
    const computed = getComputedStyle(canvas);
    let size = 0;

    const resize = () => {
      const dpr = window.devicePixelRatio || 1;
      size = canvas.clientWidth;
      canvas.width = Math.round(size * dpr);
      canvas.height = Math.round(size * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    const observer =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(resize);
    observer?.observe(canvas);

    const { samples, ghosts, ghostStepMs, strokeRatio } = PIPELINE_HALO;
    let frame = 0;

    // Enter from a plain ring, close to the wizard's resting halo.
    const motion = motionRef.current;
    motion.from = haloShape("settle");
    motion.morphStart = performance.now();

    const draw = (now: number) => {
      const p = morphProgress(motion, now, reducedMotion);
      if (p >= 1) motion.from = motion.to;
      const line = p >= 1 ? motion.to : blendShapes(motion.from, motion.to, p);
      const jolt = reducedMotion ? 0 : impulse(motion.joltAt, now);
      const pulse = reducedMotion ? 0 : impulse(motion.pulseAt, now);
      const t = reducedMotion ? 0 : now / 1000;

      const half = size / 2;
      // A quick swell on each completed step, then back to rest.
      const swell = Math.sin(Math.min(1, (now - motion.pulseAt) / 400) * Math.PI);
      const reach = half * 0.92 * (1 + 0.06 * pulse * swell);

      ctx.clearRect(0, 0, size, size);
      ctx.strokeStyle = computed.color;
      ctx.lineWidth = Math.max(1.5, size * strokeRatio);
      ctx.lineCap = "round";
      ctx.lineJoin = "round";

      // Oldest trail first so the live line paints on top.
      const trail = reducedMotion ? 0 : ghosts;
      for (let g = trail; g >= 0; g--) {
        const at = t - (g * ghostStepMs) / 1000;
        ctx.globalAlpha = g === 0 ? 1 : 0.14 * (1 - g / (trail + 1));
        ctx.beginPath();
        for (let i = 0; i <= samples; i++) {
          const u = i / samples;
          const [x, y] = line(u, at);
          const wobble = 0.05 * jolt;
          const px = x + wobble * Math.sin(18 * Math.PI * u + 11 * at);
          const py = y + wobble * Math.cos(14 * Math.PI * u + 13 * at);
          if (i === 0) ctx.moveTo(half + px * reach, half + py * reach);
          else ctx.lineTo(half + px * reach, half + py * reach);
        }
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
    };
  }, []);

  return (
    <div className={classNames(styles.halo, className)} data-shape={shape}>
      <canvas ref={canvasRef} className={styles.canvas} aria-hidden="true" />
    </div>
  );
}
