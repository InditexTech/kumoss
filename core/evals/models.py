# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Pydantic schemas for evaluation scenarios, assertions, scores, and run results."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ScenarioTier = Literal["tier1", "tier2"]
ScenarioTarget = Literal[
    "requests_filter",
    "prompt_compositor",
    "intent_checker",
    "drift_reconciliation",
    "report_generator",
    "generate_validate",
    "crud_end_to_end",
]
TerraformMode = Literal["offline_hcl", "iac_validate", "iac_plan"]
ScoreDataType = Literal["NUMERIC", "BOOLEAN", "CATEGORICAL"]


class ProviderSpec(BaseModel):
    """Terraform provider type and optional scope identifier."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    provider: str
    scope_id: str | None = None


class ScenarioContextSpec(BaseModel):
    """Inputs, fixtures, and runtime toggles for executing one scenario."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    operation: Literal["generate", "drift", "import", "apply"] = "generate"
    providers: list[ProviderSpec] = Field(default_factory=list)
    history: list[dict[str, str]] = Field(default_factory=list)
    user_queries: list[str] = Field(default_factory=list)
    repo_fixture: str | None = None
    branch_files: dict[str, str] = Field(default_factory=dict)
    session_diff_patch: str | None = None
    plan_text_fixture: str | None = None
    plan_json_fixture: str | None = None
    plan_text: str | None = None
    plan_json: dict[str, Any] | None = None
    selected_resources: list[str] = Field(default_factory=list)
    selected_abbreviations: list[str] = Field(default_factory=list)
    drift_operations: list[list[str]] = Field(default_factory=list)
    drift_mode: Literal[
        "split_task",
        "filter_reconciliation",
        "filter_exceptions",
        "reconcile_pipeline",
    ] = "filter_reconciliation"
    report_type: Literal["generate", "drift", "apply", "import"] = "generate"
    report_input: str | None = None
    enable_compliance_checker: bool | None = None
    block_on_high_impact: bool | None = None
    max_validation_iteration: int | None = None
    terraform_mode: TerraformMode = "offline_hcl"


class RequestsFilterAssertion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    expected_accepted: bool
    expected_explanation_substrings: list[str] = Field(default_factory=list)


class PromptCompositorAssertion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    must_include_templates: list[str] = Field(default_factory=list)
    optional_templates: list[str] = Field(default_factory=list)
    must_exclude_templates: list[str] = Field(default_factory=list)
    must_include_abbreviations: list[str] = Field(default_factory=list)
    min_recall: float = Field(default=1.0, ge=0.0, le=1.0)
    min_precision: float = Field(default=0.0, ge=0.0, le=1.0)


class ComplianceAssertion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    expected_passed: bool
    must_flag_rules: list[str] = Field(default_factory=list)
    must_not_flag_rules: list[str] = Field(default_factory=list)
    expected_sources: list[Literal["intent", "opa"]] = Field(default_factory=list)
    allow_policy_unavailable: bool = False


class DriftReconciliationAssertion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    expected_kept_count: int | None = None
    min_kept_count: int | None = None
    max_kept_count: int | None = None
    must_keep_substrings: list[str] = Field(default_factory=list)
    must_remove_substrings: list[str] = Field(default_factory=list)
    min_excluded_count: int | None = None


class ReportGeneratorAssertion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    expected_create: int | None = None
    expected_update: int | None = None
    expected_delete: int | None = None
    expected_recreate: int | None = None
    expected_impact_level: Literal["low", "medium", "high"] | None = None
    expected_drift_status: Literal["Succeeded", "Partial", "Failed"] | None = None
    min_remediated_resources: int | None = None
    min_whitelisted_exceptions: int | None = None
    must_mention_exception_substrings: list[str] = Field(default_factory=list)


class ResourceAssertion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    type: str
    name: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class HclAssertion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    must_parse_all_tf: bool = True
    required_resources: list[ResourceAssertion] = Field(default_factory=list)
    required_variables: list[str] = Field(default_factory=list)
    required_outputs: list[str] = Field(default_factory=list)
    required_patterns: list[str] = Field(default_factory=list)
    forbidden_patterns: list[str] = Field(default_factory=list)


class PlanResourceChangeAssertion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    type: str
    address: str | None = None
    actions: list[str] = Field(default_factory=list)
    after_subset: dict[str, Any] = Field(default_factory=dict)


class PlanDiffAssertion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    required_changes: list[PlanResourceChangeAssertion] = Field(default_factory=list)
    forbidden_actions: list[str] = Field(default_factory=list)
    expected_total_changes: int | None = None
    expected_plan_subset: dict[str, Any] | None = None


class OpaAssertion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    expected_passed: bool = True
    must_flag_rules: list[str] = Field(default_factory=list)
    must_not_flag_rules: list[str] = Field(default_factory=list)


class CrudAssertion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    expected_blocked: bool | None = None
    expected_compliance_passed: bool | None = None
    must_flag_compliance_rules: list[str] = Field(default_factory=list)


class TrajectoryThresholds(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    must_converge: bool = True
    max_validation_iterations: int | None = None
    max_llm_turns: int | None = None
    max_tool_calls: int | None = None
    max_tool_errors: int | None = None
    max_duplicate_tool_calls: int | None = None
    max_nudges: int | None = None
    max_total_tokens: int | None = None
    max_latency_ms: float | None = None


class ToolCallMatcher(BaseModel):
    """Expected or forbidden tool call pattern with optional parameter subset matching."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    name: str
    chain: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    must_succeed: bool = True


class ToolUsageAssertion(BaseModel):
    """Assertions on which tools the agent called, their order, budgets, and arguments."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    chain: str | None = None
    must_call: list[str] = Field(default_factory=list)
    must_not_call: list[str] = Field(default_factory=list)
    required_order: list[list[str]] = Field(default_factory=list)
    max_calls_per_tool: dict[str, int] = Field(default_factory=dict)
    max_errors_per_tool: dict[str, int] = Field(default_factory=dict)
    expected_calls: list[ToolCallMatcher] = Field(default_factory=list)
    forbidden_calls: list[ToolCallMatcher] = Field(default_factory=list)


class JudgeCriterion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    id: str
    description: str
    required: bool = True


class AssertionsSpec(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    requests_filter: RequestsFilterAssertion | None = None
    prompt_compositor: PromptCompositorAssertion | None = None
    compliance: ComplianceAssertion | None = None
    drift_reconciliation: DriftReconciliationAssertion | None = None
    report_generator: ReportGeneratorAssertion | None = None
    hcl: HclAssertion | None = None
    plan_diff: PlanDiffAssertion | None = None
    opa: OpaAssertion | None = None
    crud: CrudAssertion | None = None
    trajectory: TrajectoryThresholds | None = None
    tool_usage: ToolUsageAssertion | None = None
    judge_criteria: list[JudgeCriterion] = Field(default_factory=list)


class ScenarioSpec(BaseModel):
    """One declarative evaluation scenario loaded from YAML."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9._-]{0,127}$")
    name: str = Field(min_length=1)
    description: str = ""
    tier: ScenarioTier
    target: ScenarioTarget
    tags: list[str] = Field(default_factory=list)
    query: str
    context: ScenarioContextSpec = Field(default_factory=ScenarioContextSpec)
    assertions: AssertionsSpec = Field(default_factory=AssertionsSpec)
    source_path: Path | None = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def _validate_tier_target_alignment(self) -> ScenarioSpec:
        tier1_required_assertion: dict[str, str] = {
            "requests_filter": "requests_filter",
            "prompt_compositor": "prompt_compositor",
            "intent_checker": "compliance",
            "drift_reconciliation": "drift_reconciliation",
            "report_generator": "report_generator",
        }
        tier2_targets = {"generate_validate", "crud_end_to_end"}
        if self.tier == "tier1":
            if self.target not in tier1_required_assertion:
                raise ValueError(
                    f"Tier 1 scenario '{self.id}' cannot use target '{self.target}'"
                )
            field_name = tier1_required_assertion[self.target]
            if getattr(self.assertions, field_name) is None:
                raise ValueError(
                    f"Tier 1 scenario '{self.id}' (target='{self.target}') "
                    + f"must declare assertions.{field_name}"
                )
        if self.tier == "tier2" and self.target not in tier2_targets:
            raise ValueError(
                f"Tier 2 scenario '{self.id}' cannot use target '{self.target}'"
            )
        return self

    def dataset_name(self) -> str:
        """Langfuse dataset name for this scenario's tier and target."""
        return f"kumoss/{self.tier}/{self.target}"

    def dataset_item_id(self) -> str:
        """Project-unique idempotent Langfuse dataset item identifier."""
        return f"{self.dataset_name()}:{self.id}"

    def dataset_input_payload(self) -> dict[str, Any]:
        """Structured input stored on the Langfuse dataset item."""
        return {
            "id": self.id,
            "tier": self.tier,
            "target": self.target,
            "query": self.query,
            "context": self.context.model_dump(mode="json"),
        }

    def dataset_expected_output(self) -> dict[str, Any]:
        """Structured expected assertions stored on the Langfuse dataset item."""
        return self.assertions.model_dump(mode="json", exclude_none=True)


class EvalScore(BaseModel):
    """Single evaluation metric emitted by an evaluator and uploaded to Langfuse."""

    name: str
    data_type: ScoreDataType
    value: float | None = None
    string_value: str | None = None
    passed: bool = True
    comment: str = ""
    evaluator: str = ""

    @model_validator(mode="after")
    def _validate_value_shape(self) -> EvalScore:
        if self.data_type in ("NUMERIC", "BOOLEAN") and self.value is None:
            raise ValueError(f"Score '{self.name}' ({self.data_type}) requires value")
        if self.data_type == "CATEGORICAL" and not self.string_value:
            raise ValueError(f"Score '{self.name}' (CATEGORICAL) requires string_value")
        return self


class TrajectorySummary(BaseModel):
    """Aggregated telemetry captured by RecordingTracer during a scenario run."""

    converged: bool = True
    validation_iterations: int = 0
    llm_turns: int = 0
    sub_llm_turns: int = 0
    tool_calls_total: int = 0
    tool_errors: int = 0
    duplicate_tool_calls: int = 0
    nudges_triggered: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    chains_started: int = 0
    chains_completed: int = 0


class ScenarioResult(BaseModel):
    """Complete outcome for one evaluated scenario."""

    scenario_id: str
    name: str
    tier: ScenarioTier
    target: ScenarioTarget
    passed: bool
    scores: list[EvalScore] = Field(default_factory=list)
    trajectory: TrajectorySummary = Field(default_factory=TrajectorySummary)
    trace_id: str | None = None
    experiment_id: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RunReport(BaseModel):
    """Top-level report returned by the runner and optionally saved as JSON."""

    run_name: str
    prompt_source: str
    main_model: str
    small_model: str
    judge_model: str | None = None
    terraform_mode: str
    langfuse_enabled: bool
    total: int
    passed: int
    failed: int
    results: list[ScenarioResult] = Field(default_factory=list)
