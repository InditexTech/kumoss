// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import type { CSSProperties } from "react";
import classNames from "classnames";
import { usePipelineSteps } from "@/hooks/usePipelineSteps";
import { STRINGS } from "@/constants/strings";
import PipelineHalo from "../PipelineHalo/PipelineHalo";
import styles from "./PipelineSteps.module.css";

function StepMarker({ number, done }: { number: number; done: boolean }) {
  if (done) {
    return (
      <svg className={styles.check} viewBox="0 0 24 24" aria-hidden="true">
        <circle className={styles.checkDisc} cx="12" cy="12" r="12" />
        <path className={styles.checkMark} d="M7.25 12.5l3.1 3.1 6.4-6.6" />
      </svg>
    );
  }
  return (
    <>
      <svg className={styles.ring} viewBox="0 0 24 24" aria-hidden="true">
        <circle className={styles.ringTrack} cx="12" cy="12" r="11.25" />
        <circle className={styles.ringArc} cx="12" cy="12" r="11.25" />
      </svg>
      <span className={styles.number} aria-hidden="true">
        {number}
      </span>
    </>
  );
}

export default function PipelineSteps() {
  const { steps, stateOf, activeIndex, isComplete, attempt, halo, detail } =
    usePipelineSteps();
  const S = STRINGS.pipelineSteps;
  const activeLabel = steps[activeIndex]?.label;

  return (
    <div className={styles.container}>
      <PipelineHalo
        className={styles.halo}
        shape={halo}
        attempt={attempt}
        completed={activeIndex}
      />
      <div className={styles.steps}>
        <ol className={styles.list} aria-label={S.listLabel}>
          {steps.map((step, index) => {
            const state = stateOf(index);
            const isActive = state === "active";
            return (
              <li
                key={step.label}
                className={classNames(styles.step, styles[state])}
                style={{ "--i": index } as CSSProperties}
                aria-current={isActive ? "step" : undefined}
              >
                <span className={styles.marker}>
                  <StepMarker number={index + 1} done={state === "done"} />
                </span>
                <div className={styles.body}>
                  <span className={styles.label}>
                    <span className={styles.labelText}>{step.label}</span>
                    {isActive && attempt && (
                      <span key={attempt} className={styles.attempt}>
                        {S.attempt} {attempt}
                      </span>
                    )}
                  </span>
                  {isActive && detail && (
                    <span key={detail} className={styles.detail}>
                      {detail}
                    </span>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
        <span className={styles.srOnly} aria-live="polite">
          {!isComplete &&
            activeLabel &&
            `${activeLabel}, ${activeIndex + 1} ${S.stepOf} ${steps.length}`}
        </span>
      </div>
    </div>
  );
}
