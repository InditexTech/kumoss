// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import PipelineSteps from "../PipelineSteps/PipelineSteps";
import styles from "../HomeScreen.module.css";

export default function PlanningRoute() {
  return (
    <div className={`${styles.fullPage} ${styles.fullPageScroll}`}>
      <PipelineSteps />
    </div>
  );
}
