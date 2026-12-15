// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useState, useMemo, useEffect, useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import Fade from "@mui/material/Fade";
import Typography from "@mui/material/Typography";
import { useSession } from "@/contexts/SessionContext";
import { processTerraformPlan } from "@/utils/terraformUtils";
import { extractCodeFiles } from "./resultPanelUtils";
import type {
  DetailView,
  FilterId,
  SeverityFilterId,
} from "./resultPanelUtils";
import type { ImportFilterId } from "./ImportReport/ImportReport";
import PlanTab from "./PlanTab/PlanTab";
import CodeTab from "./CodeTab/CodeTab";
import ReportTab from "./ReportTab/ReportTab";
import PolicyTab from "./PolicyTab/PolicyTab";
import styles from "./ResultPanel.module.css";

const TAB_FADE_MS = 300;
const VALID_DETAILS: DetailView[] = ["impact", "costs", "change"];

export type TabId = "plan" | "code" | "report" | "policy";

interface ResultPanelProps {
  tab?: TabId;
  onTabChange?: (tab: TabId) => void;
}

export default function ResultPanel({
  tab,
  onTabChange,
}: ResultPanelProps = {}) {
  const [searchParams, setSearchParams] = useSearchParams();
  const [internalTab, setInternalTab] = useState<TabId>("report");
  const [activeFilter, setActiveFilter] = useState<FilterId>("all");
  const [importFilter, setImportFilter] = useState<ImportFilterId>("all");
  const [policyFilter, setPolicyFilter] = useState<SeverityFilterId>("all");
  const [selectedFile, setSelectedFile] = useState("");
  const [targetsOpen, setTargetsOpen] = useState(true);

  const rawDetail = searchParams.get("detail") as DetailView;
  const activeDetail: DetailView =
    rawDetail && VALID_DETAILS.includes(rawDetail) ? rawDetail : null;

  const resourceParam = searchParams.get("resource");

  const setActiveDetail = useCallback(
    (detail: DetailView, resourceName?: string) => {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev);
        if (detail) {
          next.set("detail", detail);
        } else {
          next.delete("detail");
        }
        if (resourceName) {
          next.set("resource", resourceName);
        } else {
          next.delete("resource");
        }
        return next;
      });
    },
    [setSearchParams],
  );

  const activeTab = tab ?? internalTab;

  const { session } = useSession();

  const handleTabChange = (t: TabId) => {
    if (onTabChange) {
      onTabChange(t);
    } else {
      setInternalTab(t);
      setActiveDetail(null);
    }
  };

  useEffect(() => {
    if (!activeDetail) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setActiveDetail(null);
    };
    const onClick = (e: MouseEvent) => {
      if (!(e.target as HTMLElement).closest("[data-detail-content]")) {
        setActiveDetail(null);
      }
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [activeDetail, setActiveDetail]);

  const report = session.terraform_report ?? null;
  const code = session.code ?? "";
  const planCode = useMemo(
    () => processTerraformPlan(code)["Terraform_Plan"] ?? "",
    [code],
  );
  const codeFiles = useMemo(() => extractCodeFiles(code), [code]);
  const newFiles = useMemo(
    () => new Set(session.newFiles ?? []),
    [session.newFiles],
  );
  const planTargets = session.planTargets ?? [];

  return (
    <div className={styles.panel}>
      <div className={styles.tabBar}>
        <Typography
          variant="h1"
          component="button"
          className={`${styles.tab} ${activeTab === "plan" ? styles.tabActive : ""}`}
          onClick={() => handleTabChange("plan")}
        >
          Plan
        </Typography>
        <Typography
          variant="h1"
          component="button"
          className={`${styles.tab} ${activeTab === "code" ? styles.tabActive : ""}`}
          onClick={() => handleTabChange("code")}
        >
          Code
        </Typography>
        <Typography
          variant="h1"
          component="button"
          className={`${styles.tab} ${activeTab === "report" ? styles.tabActive : ""}`}
          onClick={() => handleTabChange("report")}
        >
          Report
        </Typography>
        <Typography
          variant="h1"
          component="button"
          className={`${styles.tab} ${activeTab === "policy" ? styles.tabActive : ""}`}
          onClick={() => handleTabChange("policy")}
        >
          Policy
        </Typography>
      </div>

      <Fade in key={activeTab} timeout={TAB_FADE_MS}>
        <div className={styles.tabContent}>
          {activeTab === "plan" && (
            planCode ? (
              <PlanTab
                planCode={planCode}
                planTargets={planTargets}
                targetsOpen={targetsOpen}
                setTargetsOpen={setTargetsOpen}
              />
            ) : (
              <Typography variant="bodyText" className={styles.emptyState}>
                No terraform plan available to display.
              </Typography>
            )
          )}

          {activeTab === "code" && (
            Object.keys(codeFiles).length > 0 ? (
              <CodeTab
                codeFiles={codeFiles}
                newFiles={newFiles}
                selectedFile={selectedFile}
                setSelectedFile={setSelectedFile}
              />
            ) : (
              <Typography variant="bodyText" className={styles.emptyState}>
                No code available to display.
              </Typography>
            )
          )}

          {activeTab === "report" && report && (
            <ReportTab
              report={report}
              activeDetail={activeDetail}
              resourceParam={resourceParam}
              activeFilter={activeFilter}
              setActiveFilter={setActiveFilter}
              importFilter={importFilter}
              setImportFilter={setImportFilter}
              setActiveDetail={setActiveDetail}
            />
          )}

          {activeTab === "report" && !report && (
            <Typography variant="bodyText" className={styles.emptyState}>
              No report data available.
            </Typography>
          )}

          {activeTab === "policy" && session.compliance_report && (
            <PolicyTab
              complianceReport={session.compliance_report}
              policyFilter={policyFilter}
              setPolicyFilter={setPolicyFilter}
            />
          )}

          {activeTab === "policy" && !session.compliance_report && (
            <Typography variant="bodyText" className={styles.emptyState}>
              No policy report available.
            </Typography>
          )}
        </div>
      </Fade>
    </div>
  );
}
