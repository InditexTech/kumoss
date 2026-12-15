// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useMemo } from "react";
import Typography from "@mui/material/Typography";
import { StatusBadge } from "@/components/ui";
import {
  hasStructuredCosts,
  reportStatusVariant,
} from "../resultPanelUtils";
import type { DetailView, FilterId } from "../resultPanelUtils";
import {
  PotentialImpactCard,
  ImpactDetail,
} from "../PotentialImpact/PotentialImpact";
import {
  EstimatedCostsCard,
  CostsDetail,
} from "../EstimatedCosts/EstimatedCosts";
import ChangesTable from "../ChangesTable/ChangesTable";
import ChangeDetail from "../ChangeDetail/ChangeDetail";
import {
  DriftChangesList,
  DriftLeftovers,
  DriftResourceDetail,
} from "../DriftReport/DriftReport";
import {
  ImportedResourcesList,
  ImportExclusions,
  ImportStateAlignment,
  ImportedResourceDetail,
} from "../ImportReport/ImportReport";
import type { ImportFilterId } from "../ImportReport/ImportReport";
import { ApplyRecommendations } from "../ApplyReport/ApplyReport";
import type { TerraformReport } from "@/types";
import styles from "./ReportTab.module.css";

interface ReportTabProps {
  report: TerraformReport;
  activeDetail: DetailView;
  resourceParam: string | null;
  activeFilter: FilterId;
  setActiveFilter: (filter: FilterId) => void;
  importFilter: ImportFilterId;
  setImportFilter: (filter: ImportFilterId) => void;
  setActiveDetail: (detail: DetailView, resourceName?: string) => void;
}

export default function ReportTab({
  report,
  activeDetail,
  resourceParam,
  activeFilter,
  setActiveFilter,
  importFilter,
  setImportFilter,
  setActiveDetail,
}: ReportTabProps) {

  const driftResources = report.remediated_resources;
  const importedResources = report.imported_resources;
  const reportStatus =
    driftResources || importedResources
      ? reportStatusVariant(report.status)
      : null;
  const summaryText =
    report.execution_summary ??
    (typeof report.summary === "string" ? report.summary : undefined);

  const selectedChange = useMemo(() => {
    if (
      activeDetail !== "change" ||
      !resourceParam ||
      !report.detailed_changes
    )
      return null;
    return (
      report.detailed_changes.find((c) => c.name === resourceParam) ?? null
    );
  }, [activeDetail, resourceParam, report.detailed_changes]);

  const selectedDriftResource = useMemo(() => {
    if (activeDetail !== "change" || !resourceParam || !driftResources)
      return null;
    return (
      driftResources.find((r) => r.resource_address === resourceParam) ?? null
    );
  }, [activeDetail, resourceParam, driftResources]);

  const selectedImportedResource = useMemo(() => {
    if (activeDetail !== "change" || !resourceParam || !importedResources)
      return null;
    return (
      importedResources.find((r) => r.resource_address === resourceParam) ??
      null
    );
  }, [activeDetail, resourceParam, importedResources]);

  return (
    <>
      {summaryText && (
        <div className={styles.executionSummary}>
          <Typography
            variant="label"
            className={styles.executionSummaryLabel}
          >
            {driftResources
              ? "Drift Summary"
              : importedResources
                ? "Import Summary"
                : "Execution Summary"}
            {reportStatus && (
              <StatusBadge
                variant={reportStatus}
                className={styles.summaryStatusBadge}
              />
            )}
          </Typography>
          <Typography
            variant="bodyText"
            className={styles.executionSummaryText}
          >
            {summaryText}
          </Typography>
        </div>
      )}
      {report.potential_impact && (
        <div
          className={styles.reportCard}
          onClick={() => setActiveDetail("impact")}
          role="button"
          tabIndex={0}
          onKeyDown={(e) =>
            e.key === "Enter" && setActiveDetail("impact")
          }
        >
          <PotentialImpactCard impact={report.potential_impact} />
        </div>
      )}
      {hasStructuredCosts(report.estimated_costs) && (
        <div
          className={styles.reportCard}
          onClick={() => setActiveDetail("costs")}
          role="button"
          tabIndex={0}
          onKeyDown={(e) =>
            e.key === "Enter" && setActiveDetail("costs")
          }
        >
          <EstimatedCostsCard costs={report.estimated_costs} />
        </div>
      )}
      {importedResources ? (
        <>
          <ImportedResourcesList
            resources={importedResources}
            activeFilter={importFilter}
            setActiveFilter={setImportFilter}
            onSelect={(resource) => {
              setActiveDetail("change", resource.resource_address);
            }}
          />
          <ImportExclusions excluded={report.excluded_resources} />
          <ImportStateAlignment text={report.state_alignment} />
          <ApplyRecommendations
            recommendations={report.recommendations ?? []}
          />
        </>
      ) : driftResources ? (
        <>
          <DriftChangesList
            resources={driftResources}
            onSelect={(resource) => {
              setActiveDetail("change", resource.resource_address);
            }}
          />
          <DriftLeftovers
            unreconciled={report.unreconciled_drift}
            exceptions={report.whitelisted_exceptions}
          />
        </>
      ) : (
        <ChangesTable
          changes={report.detailed_changes ?? []}
          activeFilter={activeFilter}
          setActiveFilter={setActiveFilter}
          onSelectChange={(change) => {
            setActiveDetail("change", change.name);
          }}
        />
      )}

      {activeDetail === "impact" && report.potential_impact && (
        <ImpactDetail
          impact={report.potential_impact}
          onClose={() => setActiveDetail(null)}
        />
      )}
      {activeDetail === "costs" &&
        hasStructuredCosts(report.estimated_costs) && (
          <CostsDetail
            costs={report.estimated_costs}
            onClose={() => setActiveDetail(null)}
          />
        )}
      {activeDetail === "change" && selectedChange && (
        <ChangeDetail
          change={selectedChange}
          onClose={() => setActiveDetail(null)}
        />
      )}
      {activeDetail === "change" && selectedDriftResource && (
        <DriftResourceDetail
          resource={selectedDriftResource}
          onClose={() => setActiveDetail(null)}
        />
      )}
      {activeDetail === "change" && selectedImportedResource && (
        <ImportedResourceDetail
          resource={selectedImportedResource}
          onClose={() => setActiveDetail(null)}
        />
      )}
    </>
  );
}
