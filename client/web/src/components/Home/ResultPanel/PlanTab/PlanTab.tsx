// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import ExpandLessIcon from "@mui/icons-material/ExpandLess";
import { CodeBlock } from "@/components/ui";
import { STRINGS } from "@/constants/strings";
import styles from "./PlanTab.module.css";

const LABELS_TARGETS = STRINGS.sessions.artifactTargets;

interface PlanTabProps {
  planCode: string;
  planTargets: string[];
  targetsOpen: boolean;
  setTargetsOpen: React.Dispatch<React.SetStateAction<boolean>>;
}

export default function PlanTab({
  planCode,
  planTargets,
  targetsOpen,
  setTargetsOpen,
}: PlanTabProps) {

  return (
    <div className={styles.planView}>
      {planTargets.length > 0 && (
        <div className={styles.targets}>
          <button
            type="button"
            className={styles.targetsToggle}
            onClick={() => setTargetsOpen((open) => !open)}
            aria-expanded={targetsOpen}
          >
            {targetsOpen ? (
              <ExpandLessIcon className={styles.targetsToggleIcon} />
            ) : (
              <ExpandMoreIcon className={styles.targetsToggleIcon} />
            )}
            {`${LABELS_TARGETS} (${planTargets.length})`}
          </button>
          {targetsOpen && (
            <ul className={styles.targetsList}>
              {planTargets.map((target) => (
                <li key={target} className={styles.targetsItem}>
                  {target}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      <div className={styles.planEditor}>
        <CodeBlock
          code={planCode}
          language="hcl"
          showLineNumbers
          height="100%"
        />
      </div>
    </div>
  );
}
