// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import React, { useEffect } from "react";
import { useSession } from "@/contexts/SessionContext";
import { renderWithProviders } from "@/test/render";
import ResultPanel from "./ResultPanel";
import type { ComplianceReport, TerraformReport } from "@/types";

vi.mock("@/components/ui/CodeBlock/CodeBlock", () => ({
  default: ({ code, files }: { code?: string; files?: Record<string, string> }) => (
    <pre data-testid="code-block">{code ?? JSON.stringify(Object.keys(files ?? {}))}</pre>
  ),
}));

function SessionInjector({ patch, children }: { patch: Record<string, unknown>; children: React.ReactNode }) {
  const { updateSession } = useSession();
  useEffect(() => { updateSession(patch); }, []);
  return <>{children}</>;
}

const mockReport: TerraformReport = {
  execution_summary: "Plan: 2 to add, 1 to change",
  potential_impact: {
    banner: { level: "medium", title: "Medium Impact", description: "Some resources will change" },
    summary: "Impact summary here",
    bullet_points: [{ title: "DB changes", description: "Database will be modified" }],
  },
  estimated_costs: {
    currency: "USD",
    total_fixed_monthly_cost: 12.5,
    introduction_paragraph: "Cost impact",
    breakdown: [{ resource_type: "azurerm_vm", pricing_model: "fixed", fixed_monthly_cost: 10, notes: "Standard B2s" }],
  },
  detailed_changes: [
    { name: "azurerm_resource_group.main", action: "create", notes: "New RG", summary: "Create RG", details: "resource group main" },
    { name: "azurerm_vm.web", action: "update", notes: "Resize", summary: "Update VM", details: "vm resize" },
  ],
};

function renderResultPanel(
  props?: Partial<React.ComponentProps<typeof ResultPanel>>,
  sessionPatch?: Record<string, unknown>,
) {
  const ui = sessionPatch
    ? <SessionInjector patch={sessionPatch}><ResultPanel {...props} /></SessionInjector>
    : <ResultPanel {...props} />;

  return renderWithProviders(ui, { routerProps: { initialEntries: ["/home/results/test-id"] } });
}

describe("ResultPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders report tab by default with report data", () => {
    renderResultPanel(undefined, { terraform_report: mockReport });
    expect(screen.getByText("Execution Summary")).toBeInTheDocument();
    expect(screen.getByText("Plan: 2 to add, 1 to change")).toBeInTheDocument();
  });

  it("renders empty state when no report", () => {
    renderResultPanel();
    expect(screen.getByText("No report data available.")).toBeInTheDocument();
  });

  it("shows potential impact card", () => {
    renderResultPanel(undefined, { terraform_report: mockReport });
    expect(screen.getByText("Medium Impact")).toBeInTheDocument();
  });

  it("shows estimated costs card", () => {
    renderResultPanel(undefined, { terraform_report: mockReport });
    expect(screen.getByText("$12.50")).toBeInTheDocument();
    expect(screen.getByText("/month")).toBeInTheDocument();
  });

  it("switches to plan tab", async () => {
    const user = userEvent.setup();
    renderResultPanel(undefined, { terraform_report: mockReport, code: "<Terraform_Plan>resource {}</Terraform_Plan>" });

    await user.click(screen.getByRole("button", { name: "Plan" }));
    expect(screen.getByTestId("code-block")).toBeInTheDocument();
  });

  it("shows empty plan state when no code", async () => {
    const user = userEvent.setup();
    renderResultPanel(undefined, { terraform_report: mockReport });

    await user.click(screen.getByRole("button", { name: "Plan" }));
    expect(screen.getByText("No terraform plan available to display.")).toBeInTheDocument();
  });

  it("always offers the code tab", () => {
    renderResultPanel(undefined, { terraform_report: mockReport });
    expect(screen.getByRole("button", { name: "Code" })).toBeInTheDocument();
  });

  it("calls onTabChange when tab is controlled", async () => {
    const user = userEvent.setup();
    const onTabChange = vi.fn();
    renderResultPanel({ tab: "report", onTabChange }, { terraform_report: mockReport });

    await user.click(screen.getByRole("button", { name: "Plan" }));
    expect(onTabChange).toHaveBeenCalledWith("plan");
  });

  it("opens impact detail when impact card clicked", async () => {
    const user = userEvent.setup();
    renderResultPanel(undefined, { terraform_report: mockReport });

    await user.click(screen.getByText("Medium Impact"));
    // Bullet points only render in ImpactDetail, not PotentialImpactCard
    expect(screen.getByText("DB changes")).toBeInTheDocument();
    expect(screen.getByText("Database will be modified")).toBeInTheDocument();
  });

  it("closes detail on Escape key", async () => {
    const user = userEvent.setup();
    renderResultPanel(undefined, { terraform_report: mockReport });

    await user.click(screen.getByText("Medium Impact"));
    expect(screen.getByText("DB changes")).toBeInTheDocument();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByText("DB changes")).not.toBeInTheDocument();
  });

  it("renders changes in the changes table", () => {
    renderResultPanel(undefined, { terraform_report: mockReport });
    expect(screen.getByText("azurerm_resource_group.main")).toBeInTheDocument();
    expect(screen.getByText("azurerm_vm.web")).toBeInTheDocument();
  });

  describe("import reports", () => {
    const importReport: TerraformReport = {
      status: "Partial",
      summary: { selected: 2, imported: 1, failed: 1 },
      execution_summary: "One storage account is now managed by Terraform.",
      imported_resources: [
        {
          resource_address: "azurerm_storage_account.sta_001",
          resource_id: "/subscriptions/sub-123/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/sta001",
          status: "imported",
          details: "Storage account sta001 in rg.",
          error_message: null,
        },
        {
          resource_address: "azurerm_key_vault.kv_001",
          resource_id: "/subscriptions/sub-123/resourceGroups/rg/providers/Microsoft.KeyVault/vaults/kv001",
          status: "failed",
          details: "Key vault kv001 in rg.",
          error_message: "Error: resource already managed by Terraform",
        },
      ],
      excluded_resources: [
        {
          resource_id: "/subscriptions/sub-123/resourceGroups/rg-shared/providers/Microsoft.Storage/storageAccounts/shared",
          details: "Shared platform storage account.",
        },
      ],
      state_alignment: "No changes: the configuration matches the imported state.",
      recommendations: ["Retry the key vault import."],
    };

    it("renders the import summary, status and resources", () => {
      renderResultPanel(undefined, { terraform_report: importReport });

      expect(screen.getByText("Import Summary")).toBeInTheDocument();
      expect(screen.getByText("PARTIAL")).toBeInTheDocument();
      expect(
        screen.getByText("One storage account is now managed by Terraform."),
      ).toBeInTheDocument();
      expect(screen.getByText("azurerm_storage_account.sta_001")).toBeInTheDocument();
      expect(screen.getByText("azurerm_key_vault.kv_001")).toBeInTheDocument();
      // The plan report's action filters make no sense for an import.
      expect(screen.queryByText("Recreated")).not.toBeInTheDocument();
    });

    it("lists exclusions, state alignment and recommendations", () => {
      renderResultPanel(undefined, { terraform_report: importReport });

      expect(screen.getByText("Excluded by Import Exceptions")).toBeInTheDocument();
      expect(screen.getByText("Shared platform storage account.")).toBeInTheDocument();
      expect(
        screen.getByText("No changes: the configuration matches the imported state."),
      ).toBeInTheDocument();
      expect(screen.getByText("Retry the key vault import.")).toBeInTheDocument();
    });

    it("hides the exclusions section when nothing was withheld", () => {
      renderResultPanel(undefined, {
        terraform_report: { ...importReport, excluded_resources: [] },
      });
      expect(
        screen.queryByText("Excluded by Import Exceptions"),
      ).not.toBeInTheDocument();
    });

    it("filters to the failed imports", async () => {
      const user = userEvent.setup();
      renderResultPanel(undefined, { terraform_report: importReport });

      await user.click(screen.getByRole("button", { name: /^Failed/ }));
      expect(screen.queryByText("azurerm_storage_account.sta_001")).not.toBeInTheDocument();
      expect(screen.getByText("azurerm_key_vault.kv_001")).toBeInTheDocument();
    });

    it("opens the resource detail with its import error", async () => {
      const user = userEvent.setup();
      renderResultPanel(undefined, { terraform_report: importReport });

      await user.click(screen.getByText("azurerm_key_vault.kv_001"));
      expect(
        screen.getByText("Error: resource already managed by Terraform"),
      ).toBeInTheDocument();
      expect(screen.getByText("Key vault kv001 in rg.")).toBeInTheDocument();
    });
  });

  describe("drift reports", () => {
    const driftReport: TerraformReport = {
      status: "Succeeded",
      summary: "All drift remediated: 2 resources deleted.",
      remediated_resources: [
        {
          resource_address: "azurerm_key_vault.app",
          file_path: "key_vault_app.tf",
          changes: [
            {
              attribute_modified: "resource",
              change_description: "Deleted the Key Vault resource.",
              reason: "Marked for deletion during drift remediation.",
              details: ["Removed: azurerm_key_vault.app"],
            },
          ],
        },
        {
          resource_address: "azurerm_redis_cache.main",
          file_path: "redis_cache.tf",
          changes: [
            {
              attribute_modified: "resource",
              change_description: "Deleted the Redis Cache resource.",
              reason: "Drifted resource.",
            },
          ],
        },
      ],
    };

    it("renders the drift summary and remediated resources", () => {
      renderResultPanel(undefined, { terraform_report: driftReport });

      expect(screen.getByText("Drift Summary")).toBeInTheDocument();
      expect(
        screen.getByText("All drift remediated: 2 resources deleted."),
      ).toBeInTheDocument();
      expect(screen.getByText("Remediated Resources")).toBeInTheDocument();
      expect(screen.getByText("azurerm_key_vault.app")).toBeInTheDocument();
      expect(screen.getByText("azurerm_redis_cache.main")).toBeInTheDocument();
      // The plan report's action filters make no sense for drift.
      expect(screen.queryByText("Recreated")).not.toBeInTheDocument();
    });

    it("badges the round's status next to the drift summary", () => {
      renderResultPanel(undefined, { terraform_report: driftReport });
      expect(screen.getByText("SUCCEEDED")).toBeInTheDocument();
    });

    it("badges a partially remediated round as partial", () => {
      renderResultPanel(undefined, {
        terraform_report: { ...driftReport, status: "Partial" },
      });
      expect(screen.getByText("PARTIAL")).toBeInTheDocument();
    });

    it("leaves the plan report's summary unbadged", () => {
      renderResultPanel(undefined, {
        terraform_report: { ...mockReport, status: "Succeeded" },
      });
      expect(screen.queryByText("SUCCEEDED")).not.toBeInTheDocument();
    });

    it("opens the resource detail when a row is clicked", async () => {
      const user = userEvent.setup();
      renderResultPanel(undefined, { terraform_report: driftReport });

      await user.click(screen.getByText("azurerm_key_vault.app"));
      expect(
        screen.getByText("Marked for deletion during drift remediation."),
      ).toBeInTheDocument();
      expect(
        screen.getByText("Removed: azurerm_key_vault.app"),
      ).toBeInTheDocument();
    });

    it("claims no leftover drift when the round left none", () => {
      renderResultPanel(undefined, { terraform_report: driftReport });

      expect(screen.queryByText("Drift Not Reconciled")).not.toBeInTheDocument();
      expect(
        screen.queryByText("Left Alone by Exception Rules"),
      ).not.toBeInTheDocument();
    });

    it("keeps unreconciled drift apart from the whitelisted exceptions", () => {
      renderResultPanel(undefined, {
        terraform_report: {
          ...driftReport,
          status: "Partial",
          unreconciled_drift: [
            {
              resource_address: "azurerm_postgresql_server.db",
              reason: "The iteration limit was reached.",
              details: ["The sku_name still differs."],
            },
          ],
          whitelisted_exceptions: [
            {
              resource_address: "azurerm_storage_account.shared",
              change: "The created_at tag differs.",
              rule: "The provider reports a permanent false diff on it.",
            },
          ],
        },
      });

      expect(screen.getByText("Drift Not Reconciled")).toBeInTheDocument();
      expect(
        screen.getByText("The iteration limit was reached."),
      ).toBeInTheDocument();
      expect(screen.getByText("The sku_name still differs.")).toBeInTheDocument();
      expect(
        screen.getByText("Left Alone by Exception Rules"),
      ).toBeInTheDocument();
      expect(
        screen.getByText("The created_at tag differs."),
      ).toBeInTheDocument();
      expect(
        screen.getByText("The provider reports a permanent false diff on it."),
      ).toBeInTheDocument();
    });
  });
});

/**
 * The addresses a targeted plan was narrowed to. They come from the plan
 * artifact the session resolver selected (`session_outcome.fetchPlanContent`),
 * not from the report, so they are session state rather than report data.
 */
describe("ResultPanel plan targets", () => {
  const TARGETS = ["azurerm_key_vault.a", "azurerm_resource_group.main"];

  function renderPlanTab(patch: Record<string, unknown>) {
    return renderResultPanel({ tab: "plan" }, {
      terraform_report: mockReport,
      code: "<Terraform_Plan>resource {}</Terraform_Plan>",
      ...patch,
    });
  }

  it("lists every target, open by default", () => {
    renderPlanTab({ planTargets: TARGETS });

    expect(screen.getByText("Targets (2)")).toBeInTheDocument();
    for (const target of TARGETS) {
      expect(screen.getByText(target)).toBeInTheDocument();
    }
  });

  it("collapses the list without losing the count", async () => {
    const user = userEvent.setup();
    renderPlanTab({ planTargets: TARGETS });

    await user.click(screen.getByRole("button", { name: /Targets \(2\)/ }));

    expect(screen.getByText("Targets (2)")).toBeInTheDocument();
    expect(screen.queryByText(TARGETS[0])).toBeNull();
  });

  it("renders no targets block for an untargeted plan", () => {
    renderPlanTab({ planTargets: [] });

    expect(screen.queryByText(/Targets/)).toBeNull();
    expect(screen.getByTestId("code-block")).toBeInTheDocument();
  });

  it("renders no targets block when the session carries none", () => {
    renderPlanTab({});

    expect(screen.queryByText(/Targets/)).toBeNull();
  });

  it("keeps the targets out of the empty plan state", () => {
    renderResultPanel({ tab: "plan" }, {
      terraform_report: mockReport,
      planTargets: TARGETS,
    });

    expect(
      screen.getByText("No terraform plan available to display."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Targets/)).toBeNull();
  });
});

describe("ResultPanel policy tab", () => {
  const mockComplianceReport: ComplianceReport = {
    passed: false,
    violations: [
      {
        rule_id: "command_execution",
        severity: "error",
        resource: "module.gcp_whitelist.data.external.python_output",
        message: "runs a program on every plan; use a native data source.",
        suggested_fix: null,
        source: "opa",
      },
      {
        rule_id: "provider_version_pin",
        severity: "warning",
        resource: null,
        message: "Provider google is constrained to exact version.",
        suggested_fix: null,
        source: "opa",
      },
    ],
    summary: "Blocked by the compliance policy: 1 finding.",
    checked_rules: [
      "command_execution",
      "critical_deletion",
      "provider_version_pin",
    ],
    policy_revisions: ["general/policies/compliance@1"],
  };

  it("renders the policy tab button", () => {
    renderResultPanel(undefined, { terraform_report: mockReport });
    expect(screen.getByRole("button", { name: "Policy" })).toBeInTheDocument();
  });

  it("shows the policy summary card when the tab is active", () => {
    renderResultPanel(
      { tab: "policy" },
      { compliance_report: mockComplianceReport },
    );

    expect(screen.getByText("Policy Summary")).toBeInTheDocument();
    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(screen.getByText("Blocked by the compliance policy: 1 finding.")).toBeInTheDocument();
  });

  it("renders violations sorted by severity", () => {
    renderResultPanel(
      { tab: "policy" },
      { compliance_report: mockComplianceReport },
    );

    expect(
      screen.getByText("runs a program on every plan; use a native data source."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Provider google is constrained to exact version."),
    ).toBeInTheDocument();
  });

  it("filters violations by severity", async () => {
    const user = userEvent.setup();
    renderResultPanel(
      { tab: "policy" },
      { compliance_report: mockComplianceReport },
    );

    expect(screen.getByRole("button", { name: /^Error/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Warning/ })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^Error/ }));
    expect(
      screen.getByText("runs a program on every plan; use a native data source."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Provider google is constrained to exact version."),
    ).not.toBeInTheDocument();
  });

  it("shows the passed badge when compliance passes", () => {
    renderResultPanel(
      { tab: "policy" },
      {
        compliance_report: {
          ...mockComplianceReport,
          passed: true,
          violations: [],
        },
      },
    );

    expect(screen.getByText("Policy Summary")).toBeInTheDocument();
    expect(screen.getByText("Passed")).toBeInTheDocument();
  });

  it("shows empty state when no compliance report exists", () => {
    renderResultPanel({ tab: "policy" });
    expect(
      screen.getByText("No policy report available."),
    ).toBeInTheDocument();
  });

  it("switches to the policy tab on click", async () => {
    const user = userEvent.setup();
    renderResultPanel(undefined, {
      terraform_report: mockReport,
      compliance_report: mockComplianceReport,
    });

    await user.click(screen.getByRole("button", { name: "Policy" }));
    expect(screen.getByText("Policy Summary")).toBeInTheDocument();
    expect(screen.getByText("Failed")).toBeInTheDocument();
  });
});
