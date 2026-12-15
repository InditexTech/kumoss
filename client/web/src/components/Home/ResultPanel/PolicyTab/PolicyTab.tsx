// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import Typography from "@mui/material/Typography";
import { ComplianceRules } from "../ComplianceReport/ComplianceReport";
import ViolationsTable from "../ViolationsTable/ViolationsTable";
import type { SeverityFilterId } from "../resultPanelUtils";
import type { ComplianceReport } from "@/types";
import styles from "./PolicyTab.module.css";

interface PolicyTabProps {
  complianceReport: ComplianceReport;
  policyFilter: SeverityFilterId;
  setPolicyFilter: (filter: SeverityFilterId) => void;
}

export default function PolicyTab({
  complianceReport,
  policyFilter,
  setPolicyFilter,
}: PolicyTabProps) {

  return (
    <>
      <div className={styles.policySummaryCard}>
        <Typography variant="h4" className={styles.policySummaryLabel}>
          Policy Summary
        </Typography>
        <Typography
          variant="headline"
          component="h2"
          className={`${styles.policySummaryHeadline} ${complianceReport.passed ? styles.passed : styles.failed}`}
        >
          {complianceReport.passed ? "Passed" : "Failed"}
        </Typography>
        {complianceReport.summary && (
          <Typography
            variant="subtitle2"
            className={styles.policySummaryDescription}
          >
            {complianceReport.summary}
          </Typography>
        )}
      </div>
      <ComplianceRules
        rules={complianceReport.checked_rules}
        violations={complianceReport.violations}
      />
      <ViolationsTable
        violations={complianceReport.violations ?? []}
        activeFilter={policyFilter}
        setActiveFilter={setPolicyFilter}
      />
    </>
  );
}
