// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useMemo } from "react";
import Typography from "@mui/material/Typography";
import { StatusBadge } from "@/components/ui";
import { SEVERITY_FILTERS } from "../resultPanelUtils";
import type { SeverityFilterId } from "../resultPanelUtils";
import {
  sortedViolations,
  violationSource,
} from "../ComplianceReport/ComplianceReport";
import type { ComplianceViolation } from "@/types";
import styles from "./ViolationsTable.module.css";

const SOURCE_LABELS = {
  opa: { label: "policy", title: "Reported by the OPA compliance policy" },
  intent: {
    label: "intent",
    title: "Reported by the intent check: the plan does not match the requests",
  },
} as const;

interface ViolationsTableProps {
  violations: ComplianceViolation[];
  activeFilter: SeverityFilterId;
  setActiveFilter: (f: SeverityFilterId) => void;
}

export default function ViolationsTable({
  violations,
  activeFilter,
  setActiveFilter,
}: ViolationsTableProps) {
  const counts = useMemo(() => {
    const c: Record<string, number> = {
      critical: 0,
      error: 0,
      warning: 0,
      info: 0,
    };
    violations.forEach((v) => {
      if (v.severity in c) c[v.severity]++;
    });
    return c;
  }, [violations]);

  const filtered = useMemo(() => {
    const sorted = sortedViolations(violations);
    return activeFilter === "all"
      ? sorted
      : sorted.filter((v) => v.severity === activeFilter);
  }, [violations, activeFilter]);

  return (
    <>
      <div className={styles.filterBar}>
        {SEVERITY_FILTERS.map(({ id, label }) => {
          const count = id === "all" ? violations.length : (counts[id] ?? 0);
          return (
            <Typography
              variant="subtitleSemiBold"
              component="button"
              key={id}
              className={`${styles.filterTab} ${activeFilter === id ? styles.filterTabActive : ""}`}
              onClick={() => setActiveFilter(id)}
            >
              {label}
              <Typography
                variant="micro"
                component="span"
                sx={{ fontWeight: 500 }}
                className={styles.filterCount}
              >
                {count}
              </Typography>
            </Typography>
          );
        })}
      </div>

      <div className={styles.violationsTable}>
        {filtered.map((violation, i) => {
          const source = violationSource(violation);
          return (
            <div
              key={`${violation.rule_id}-${i}`}
              className={styles.violationEntry}
            >
              <div className={styles.violationRow}>
                <StatusBadge variant={violation.severity} />
                <div className={styles.violationContent}>
                  <div className={styles.violationHeader}>
                    <Typography
                      variant="subtitleSemiBold"
                      component="span"
                      className={styles.ruleId}
                    >
                      {violation.rule_id}
                    </Typography>
                  </div>
                  {violation.resource && (
                    <Typography variant="subtitle2" className={styles.resource}>
                      {violation.resource}
                    </Typography>
                  )}
                  <Typography variant="bodyText" className={styles.message}>
                    {violation.message}
                  </Typography>
                  {violation.suggested_fix && (
                    <Typography variant="body2" className={styles.suggestedFix}>
                      Suggested fix: {violation.suggested_fix}
                    </Typography>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </>
  );
}
