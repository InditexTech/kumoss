# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Scenario execution engine, dataset synchronization, and Langfuse score upload."""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from opentelemetry.sdk.trace import TracerProvider
from src.application.exceptions import RequestFilterException
from src.domains.dto import ComplianceCheckReport, TerraformPlanDTO
from src.domains.entities import History
from src.domains.exceptions import ValidationLoopExceededError
from src.domains.services.tracer_service import TracerService
from src.domains.value_objects import Conventions
from src.infrastructure.telemetry.langfuse_tracer import LangfuseTracer
from src.shared.config import system_config
from src.shared.constants import OperationType, ReportType

from evals.evaluators import (
    BaseEvaluator,
    CrudOutcomeEvaluator,
    EvaluationArtifacts,
    HclAstEvaluator,
    LLMJudgeEvaluator,
    OpaPolicyEvaluator,
    PlanDiffEvaluator,
    Tier1Evaluator,
    ToolUsageEvaluator,
    TrajectoryEvaluator,
)
from evals.factory import EvalAppFactory, EvalRunConfig, EvalServiceBundle
from evals.harness.db_shim import (
    InMemoryDatabaseShim,
    InMemoryObjectStorage,
    install_orchestration_proxy,
    orchestration_override,
)
from evals.harness.langfuse_client import LangfuseEvalClient
from evals.harness.otel_bridge import (
    eval_telemetry_provider,
    scenario_trace_context,
)
from evals.harness.prompt_source import prompt_source_override
from evals.harness.recording_tracer import RecordingTracer
from evals.harness.workspace_builder import WorkspaceFixtureBuilder
from evals.loader import resolve_plan_fixture
from evals.models import (
    EvalScore,
    RunReport,
    ScenarioResult,
    ScenarioSpec,
    TrajectorySummary,
)


_logger = logging.getLogger(__name__)


def generate_run_name(prefix: str = "eval") -> str:
    """Build a unique timestamped run name suffixed with the short git SHA when available."""
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    sha = _short_git_sha()
    return f"{prefix}-{stamp}-{sha}" if sha else f"{prefix}-{stamp}"


def _short_git_sha() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except OSError:
        pass
    return ""


@dataclass(frozen=True)
class SyncedDataset:
    """Langfuse dataset server ID and number of items synced."""

    id: str
    item_count: int


async def sync_scenarios_to_langfuse(
    scenarios: Sequence[ScenarioSpec],
    client: LangfuseEvalClient,
) -> dict[str, SyncedDataset]:
    """Idempotently upsert datasets and items for ``scenarios`` into Langfuse."""
    grouped: dict[str, list[ScenarioSpec]] = {}
    for spec in scenarios:
        grouped.setdefault(spec.dataset_name(), []).append(spec)

    synced: dict[str, SyncedDataset] = {}
    item_sem = asyncio.Semaphore(8)

    for dataset_name, items in sorted(grouped.items()):
        sample = items[0]
        dataset = await client.upsert_dataset(
            name=dataset_name,
            description=f"Kumoss {sample.tier} evaluation dataset for {sample.target}",
            metadata={"tier": sample.tier, "target": sample.target},
        )
        dataset_id = str(dataset.get("id") or "")

        async def _upsert_item(spec: ScenarioSpec, ds_name: str = dataset_name) -> None:
            async with item_sem:
                _ = await client.upsert_dataset_item(
                    dataset_name=ds_name,
                    item_id=spec.dataset_item_id(),
                    input_payload=spec.dataset_input_payload(),
                    expected_output=spec.dataset_expected_output(),
                    metadata={
                        "name": spec.name,
                        "description": spec.description,
                        "tier": spec.tier,
                        "target": spec.target,
                        "tags": spec.tags,
                        "providers": [p.provider for p in spec.context.providers],
                    },
                )

        _ = await asyncio.gather(*(_upsert_item(spec) for spec in items))
        synced[dataset_name] = SyncedDataset(id=dataset_id, item_count=len(items))
    return synced


class EvalRunner:
    """Executes Tier 1 and Tier 2 scenarios, scores outcomes, and publishes to Langfuse."""

    def __init__(
        self,
        config: EvalRunConfig,
        *,
        factory: EvalAppFactory | None = None,
        langfuse_client: LangfuseEvalClient | None = None,
        otel_provider: TracerProvider | None = None,
        fixtures_dir: Path | None = None,
        workspaces_base_dir: Path | None = None,
        evaluators: Sequence[BaseEvaluator] | None = None,
    ) -> None:
        self._config: EvalRunConfig = config
        self._factory: EvalAppFactory = factory or EvalAppFactory(config)
        self._langfuse_client: LangfuseEvalClient | None = langfuse_client
        self._otel_provider: TracerProvider | None = otel_provider
        self._fixtures_dir: Path | None = fixtures_dir
        self._workspaces_base_dir: Path | None = workspaces_base_dir
        self._custom_evaluators: Sequence[BaseEvaluator] | None = evaluators

    async def run(self, scenarios: Sequence[ScenarioSpec]) -> RunReport:
        """Run all ``scenarios`` and return a structured ``RunReport``."""
        run_name = self._config.run_name or generate_run_name()
        langfuse_enabled, owns_client, lf_client = await self._resolve_langfuse()

        try:
            synced_datasets: dict[str, SyncedDataset] = {}
            if langfuse_enabled and lf_client is not None and scenarios:
                synced_datasets = await sync_scenarios_to_langfuse(scenarios, lf_client)

            builder = WorkspaceFixtureBuilder(
                run_id=run_name,
                base_dir=self._workspaces_base_dir,
                fixtures_dir=self._fixtures_dir,
                keep_workspaces=self._config.keep_workspaces,
            )

            semaphore = asyncio.Semaphore(max(1, self._config.concurrency))
            db_shim = InMemoryDatabaseShim()

            with (
                eval_telemetry_provider(
                    enabled=langfuse_enabled,
                    provider=self._otel_provider,
                ),
                prompt_source_override(self._config.prompt_source),
                install_orchestration_proxy(),
                db_shim,
            ):

                async def _bounded(spec: ScenarioSpec) -> ScenarioResult:
                    async with semaphore:
                        ds = synced_datasets.get(spec.dataset_name())
                        try:
                            return await self._execute_isolated(
                                spec=spec,
                                run_name=run_name,
                                dataset_id=ds.id if ds else None,
                                builder=builder,
                                db_shim=db_shim,
                                langfuse_enabled=langfuse_enabled,
                                lf_client=lf_client,
                            )
                        except Exception as exc:
                            err = f"{type(exc).__name__}: {exc}"
                            _logger.exception(
                                "Scenario %s failed outside target execution", spec.id
                            )
                            return ScenarioResult(
                                scenario_id=spec.id,
                                name=spec.name,
                                tier=spec.tier,
                                target=spec.target,
                                passed=False,
                                trajectory=TrajectorySummary(converged=False),
                                error=err,
                                metadata={
                                    "prompt_source": self._config.prompt_source,
                                    "main_model": self._config.resolved_main_model,
                                    "small_model": self._config.resolved_small_model,
                                    "terraform_mode": self._factory.effective_terraform_mode(
                                        spec
                                    ),
                                    "offline_tools": self._config.offline_tools,
                                },
                            )

                results = list(
                    await asyncio.gather(*(_bounded(spec) for spec in scenarios))
                )
        finally:
            if owns_client and lf_client is not None:
                await lf_client.close()

        passed_count = sum(1 for r in results if r.passed)
        return RunReport(
            run_name=run_name,
            prompt_source=self._config.prompt_source,
            main_model=self._config.resolved_main_model,
            small_model=self._config.resolved_small_model,
            judge_model=(
                self._config.resolved_judge_model if self._config.enable_judge else None
            ),
            terraform_mode=self._config.terraform_mode_override,
            langfuse_enabled=langfuse_enabled,
            total=len(results),
            passed=passed_count,
            failed=len(results) - passed_count,
            results=results,
        )

    async def _resolve_langfuse(
        self,
    ) -> tuple[bool, bool, LangfuseEvalClient | None]:
        mode = self._config.langfuse_mode
        if mode == "off":
            return False, False, None

        if self._langfuse_client is not None:
            if mode == "on":
                return True, False, self._langfuse_client
            healthy = await self._langfuse_client.health_check()
            return healthy, False, self._langfuse_client if healthy else None

        client = LangfuseEvalClient.from_system_config()
        if mode == "on":
            return True, True, client
        healthy = await client.health_check()
        if not healthy:
            await client.close()
            return False, False, None
        return True, True, client

    async def _execute_isolated(
        self,
        *,
        spec: ScenarioSpec,
        run_name: str,
        dataset_id: str | None,
        builder: WorkspaceFixtureBuilder,
        db_shim: InMemoryDatabaseShim,
        langfuse_enabled: bool,
        lf_client: LangfuseEvalClient | None,
    ) -> ScenarioResult:
        start_perf = time.perf_counter()
        enable_cc = spec.context.enable_compliance_checker
        if spec.target == "intent_checker" and enable_cc is None:
            enable_cc = True

        run_meta: dict[str, Any] = {
            "prompt_source": self._config.prompt_source,
            "main_model": self._config.resolved_main_model,
            "small_model": self._config.resolved_small_model,
            "terraform_mode": self._factory.effective_terraform_mode(spec),
            "offline_tools": self._config.offline_tools,
        }

        with orchestration_override(
            enable_compliance_checker=enable_cc,
            max_validation_iteration=spec.context.max_validation_iteration,
            block_on_high_impact=spec.context.block_on_high_impact,
        ):
            async with builder.build_async(spec) as ws:
                bundle = self._factory.build_bundle(spec, ws.repo_dir, ws.branch_name)
                delegate_tracer = (
                    LangfuseTracer(
                        session_id=bundle.ctx.id,
                        user_id=bundle.ctx.user_id,
                        providers=bundle.ctx.provider_types,
                        repo_uri=bundle.ctx.repo_uri,
                        root_module_path=bundle.ctx.root_module_path,
                        operation=bundle.ctx.operation,
                        branch_name=bundle.ctx.branch_name,
                    )
                    if langfuse_enabled
                    else None
                )
                recording_tracer = RecordingTracer(delegate=delegate_tracer)

                experiment_description = (
                    f"prompts={self._config.prompt_source}, "
                    + f"main={self._config.resolved_main_model}, "
                    + f"small={self._config.resolved_small_model}"
                )
                with scenario_trace_context(
                    spec,
                    session_id=str(bundle.ctx.id),
                    run_name=run_name,
                    experiment_id=f"{run_name}:{spec.dataset_name()}",
                    experiment_name=f"{run_name} ({spec.tier}/{spec.target})",
                    experiment_description=experiment_description,
                    dataset_id=dataset_id,
                    metadata=run_meta,
                    enabled=langfuse_enabled,
                ) as trace_handle:
                    token = TracerService.set_current_tracer(recording_tracer)
                    converged = True
                    unhandled_exception = False
                    error_msg: str | None = None
                    tier1_output: Any = None
                    plan_text = ""
                    plan_json: dict[str, Any] | None = None
                    crud_blocked: bool | None = None
                    compliance_report: ComplianceCheckReport | None = None

                    pre_dispatch_rev = await asyncio.to_thread(
                        _git_head_rev, ws.repo_dir
                    )
                    try:
                        outcome = await self._dispatch_target(spec, bundle, db_shim)
                        converged = outcome["converged"]
                        tier1_output = outcome.get("tier1_output")
                        plan_text = outcome.get("plan_text", "")
                        plan_json = outcome.get("plan_json")
                        crud_blocked = outcome.get("crud_blocked")
                        compliance_report = outcome.get("compliance_report")
                        error_msg = outcome.get("error")
                    except Exception as exc:  # noqa: BLE001 - isolate per-scenario failures from the run
                        converged = False
                        unhandled_exception = True
                        error_msg = f"{type(exc).__name__}: {exc}"
                        trace_handle.set_error(error_msg)

                    total_latency_ms = (time.perf_counter() - start_perf) * 1000.0
                    trajectory = recording_tracer.summarize(
                        converged=converged,
                        total_latency_ms=total_latency_ms,
                    )
                    git_diff = await asyncio.to_thread(
                        _git_diff_from_base, ws.repo_dir, pre_dispatch_rev
                    )

                    artifacts = EvaluationArtifacts(
                        scenario=spec,
                        trajectory=trajectory,
                        tool_calls=list(recording_tracer.tool_calls),
                        repo_dir=ws.repo_dir,
                        git_diff=git_diff,
                        plan_text=plan_text,
                        plan_json=plan_json,
                        tier1_output=tier1_output,
                        crud_blocked=crud_blocked,
                        compliance_report=compliance_report,
                        error=error_msg,
                    )

                    scores: list[EvalScore] = []
                    evaluator_error: str | None = None
                    try:
                        for evaluator in self._build_evaluators(spec):
                            if (
                                isinstance(evaluator, LLMJudgeEvaluator)
                                and unhandled_exception
                            ):
                                scores.append(
                                    EvalScore(
                                        name="judge_skipped",
                                        data_type="BOOLEAN",
                                        value=0.0,
                                        passed=False,
                                        comment=f"Skipped LLM judge due to execution error: {error_msg}",
                                        evaluator=evaluator.name,
                                    )
                                )
                                continue
                            try:
                                scores.extend(await evaluator.evaluate(artifacts))
                            except Exception as exc:
                                eval_err = f"{type(exc).__name__}: {exc}"
                                _logger.warning(
                                    "Evaluator %s failed for scenario %s: %s",
                                    evaluator.name,
                                    spec.id,
                                    eval_err,
                                )
                                scores.append(
                                    EvalScore(
                                        name=f"{evaluator.name}_error",
                                        data_type="BOOLEAN",
                                        value=0.0,
                                        passed=False,
                                        comment=f"Evaluator '{evaluator.name}' failed: {eval_err}",
                                        evaluator=evaluator.name,
                                    )
                                )
                                if evaluator_error is None:
                                    evaluator_error = eval_err
                    finally:
                        TracerService.reset_current_tracer(token)

                    if evaluator_error is not None:
                        if error_msg is None:
                            error_msg = evaluator_error
                        trace_handle.set_error(evaluator_error)

                    allows_non_convergence = (
                        spec.assertions.trajectory is not None
                        and not spec.assertions.trajectory.must_converge
                    )
                    passed = (
                        (not unhandled_exception)
                        and (error_msg is None or allows_non_convergence)
                        and all(s.passed for s in scores)
                    )

                    trace_handle.set_output(
                        {
                            "passed": passed,
                            "error": error_msg,
                            "scores": [s.model_dump(mode="json") for s in scores],
                        }
                    )
                    trace_id = trace_handle.trace_id
                    experiment_id = trace_handle.experiment_id

        if langfuse_enabled and lf_client is not None and trace_id is not None:
            try:
                await self._publish_scores_to_langfuse(
                    lf_client=lf_client,
                    spec=spec,
                    run_name=run_name,
                    trace_id=trace_id,
                    scores=scores,
                    passed=passed,
                )
            except httpx.HTTPError as exc:
                logging.warning(
                    "Failed to upload Langfuse scores for scenario %s: %s",
                    spec.id,
                    exc,
                )
                run_meta["score_upload_error"] = str(exc)

        return ScenarioResult(
            scenario_id=spec.id,
            name=spec.name,
            tier=spec.tier,
            target=spec.target,
            passed=passed,
            scores=scores,
            trajectory=trajectory,
            trace_id=trace_id,
            experiment_id=experiment_id,
            error=error_msg,
            metadata=run_meta,
        )

    def _build_evaluators(self, spec: ScenarioSpec) -> list[BaseEvaluator]:
        if self._custom_evaluators is not None:
            return list(self._custom_evaluators)
        evaluators: list[BaseEvaluator] = [
            TrajectoryEvaluator(),
            ToolUsageEvaluator(),
            Tier1Evaluator(),
            HclAstEvaluator(),
            PlanDiffEvaluator(),
            OpaPolicyEvaluator(),
            CrudOutcomeEvaluator(),
        ]
        if self._config.enable_judge and spec.assertions.judge_criteria:
            evaluators.append(self._factory.build_judge_evaluator())
        return evaluators

    async def _dispatch_target(
        self,
        spec: ScenarioSpec,
        bundle: EvalServiceBundle,
        db_shim: InMemoryDatabaseShim,
    ) -> dict[str, Any]:
        target = spec.target

        if target == "requests_filter":
            try:
                await bundle.requests_filter_svc.filter(
                    spec.query, bundle.ctx.history, bundle.ctx.operation
                )
                return {
                    "converged": True,
                    "tier1_output": {"accepted": True, "explanation": ""},
                }
            except RequestFilterException as exc:
                return {
                    "converged": True,
                    "tier1_output": {"accepted": False, "explanation": exc.message},
                }

        if target == "prompt_compositor":
            conventions = await bundle.template_svc.compose_template(
                spec.query, bundle.ctx.history
            )
            return {"converged": True, "tier1_output": conventions}

        if target == "intent_checker":
            plan_text = self._load_plan_text(spec)
            plan_json = self._load_plan_json(spec)
            report = await bundle.compliance_svc.check(
                ctx=bundle.ctx,
                plan=plan_text,
                plan_json=plan_json,
                resources=list(spec.context.selected_resources),
            )
            return {
                "converged": True,
                "tier1_output": report,
                "plan_text": plan_text,
                "plan_json": plan_json,
                "compliance_report": report,
            }

        if target == "drift_reconciliation":
            mode = spec.context.drift_mode
            if mode == "split_task":
                out: Any = await bundle.task_svc.split_task(
                    spec.query, OperationType(spec.context.operation)
                )
            elif mode == "filter_reconciliation":
                out = await bundle.task_svc.filter_reconciliation(
                    spec.context.drift_operations
                )
            elif mode == "filter_exceptions":
                out = await bundle.task_svc.filter_exceptions(
                    spec.context.drift_operations
                )
            else:
                reconciled = await bundle.task_svc.filter_reconciliation(
                    spec.context.drift_operations
                )
                out = await bundle.task_svc.filter_exceptions(reconciled)
            return {"converged": True, "tier1_output": out}

        if target == "report_generator":
            content = (
                spec.context.report_input or self._load_plan_text(spec) or spec.query
            )
            report_out = await bundle.report_svc.generate_report(
                ctx=bundle.ctx,
                type=ReportType(spec.context.report_type),
                content=content,
            )
            return {
                "converged": True,
                "tier1_output": report_out,
                "plan_text": content,
            }

        if target == "generate_validate":
            if spec.context.selected_resources:
                conventions = Conventions(
                    templates=list(spec.context.selected_resources),
                    abbreviations=list(spec.context.selected_abbreviations),
                )
            else:
                conventions = await bundle.template_svc.compose_template(
                    spec.query, bundle.ctx.history
                )

            tf_mode = self._factory.effective_terraform_mode(spec)

            async def _validator(local_history: History) -> TerraformPlanDTO:
                targets = (
                    await bundle.target_svc.generate_session(local_history)
                    if tf_mode == "iac_plan"
                    else []
                )
                return await bundle.terraform_svc.plan(targets=targets)

            max_iters = (
                spec.context.max_validation_iteration
                or system_config.orchestration.max_validation_iteration
            )
            try:
                plan_res = await bundle.validation_svc.generate_and_validate(
                    q=spec.query,
                    ctx=bundle.ctx,
                    validator=_validator,
                    conventions=conventions,
                    operation_type=OperationType(spec.context.operation),
                    max_iterations=max_iters,
                )
            except ValidationLoopExceededError as exc:
                last_stdout = exc.result.stdout if exc.result else ""
                last_feedback = exc.result.feedback if exc.result else exc.message
                return {
                    "converged": False,
                    "plan_text": last_stdout or last_feedback,
                    "error": f"ValidationLoopExceededError: {last_feedback}",
                }

            plan_json_data: dict[str, Any] | None = None
            if plan_res.plan is not None:
                drift_res = await bundle.terraform_svc.drift(plan_res.plan)
                plan_json_data = drift_res.plan_json

            return {
                "converged": plan_res.ok,
                "plan_text": plan_res.stdout,
                "plan_json": plan_json_data,
            }

        if target == "crud_end_to_end":
            bg_task = await bundle.crud_handler.handle(spec.query)
            await bg_task()

            blocked = await db_shim.is_session_blocked(bundle.ctx.id)
            compliance_out = await _load_latest_compliance_report(
                db_shim, bundle.storage, bundle.ctx.round_id
            )
            plan_txt = await _load_latest_plan_text(
                db_shim, bundle.storage, bundle.ctx.round_id
            )
            plan_json_out = bundle.terraform_svc.last_plan_json
            return {
                "converged": True,
                "plan_text": plan_txt,
                "plan_json": plan_json_out,
                "crud_blocked": blocked,
                "compliance_report": compliance_out,
            }

        raise ValueError(f"Unsupported scenario target: {target}")

    def _load_plan_text(self, spec: ScenarioSpec) -> str:
        if spec.context.plan_text is not None:
            return spec.context.plan_text
        if spec.context.plan_text_fixture:
            path = resolve_plan_fixture(
                spec.context.plan_text_fixture, fixtures_dir=self._fixtures_dir
            )
            return path.read_text(encoding="utf-8")
        return ""

    def _load_plan_json(self, spec: ScenarioSpec) -> dict[str, Any] | None:
        if spec.context.plan_json is not None:
            return spec.context.plan_json
        if spec.context.plan_json_fixture:
            path = resolve_plan_fixture(
                spec.context.plan_json_fixture, fixtures_dir=self._fixtures_dir
            )
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        return None

    async def _publish_scores_to_langfuse(
        self,
        *,
        lf_client: LangfuseEvalClient,
        spec: ScenarioSpec,
        run_name: str,
        trace_id: str,
        scores: Sequence[EvalScore],
        passed: bool,
    ) -> None:
        # Attach per-scenario scores to trace_id only: Langfuse v4 links traces
        # to experiments and dataset runs natively via langfuse.experiment.*
        # OTel attributes, and aggregates trace scores onto the experiment view.
        sem = asyncio.Semaphore(5)

        async def _upload_one(
            *,
            score_id: str,
            name: str,
            data_type: Any,
            value: float | None = None,
            string_value: str | None = None,
            comment: str | None = None,
        ) -> None:
            async with sem:
                await lf_client.create_score(
                    score_id=score_id,
                    trace_id=trace_id,
                    name=name,
                    data_type=data_type,
                    value=value,
                    string_value=string_value,
                    comment=comment,
                )

        tasks = [
            _upload_one(
                score_id=f"{run_name}:{spec.id}:overall_passed",
                name="overall_passed",
                data_type="BOOLEAN",
                value=1.0 if passed else 0.0,
                comment="All scenario gates passed"
                if passed
                else "One or more gates failed",
            ),
            *(
                _upload_one(
                    score_id=f"{run_name}:{spec.id}:{score.name}",
                    name=score.name,
                    data_type=score.data_type,
                    value=score.value,
                    string_value=score.string_value,
                    comment=score.comment,
                )
                for score in scores
            ),
        ]
        _ = await asyncio.gather(*tasks)


def _git_head_rev(repo_dir: Path) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_dir.as_posix(),
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        if proc.returncode == 0:
            rev = proc.stdout.strip()
            return rev or None
    except OSError:
        pass
    return None


def _git_diff_from_base(repo_dir: Path, base_rev: str | None) -> str:
    diff_spec = f"{base_rev}..HEAD" if base_rev else "main...HEAD"
    try:
        proc = subprocess.run(
            ["git", "--no-pager", "diff", diff_spec],
            cwd=repo_dir.as_posix(),
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        if proc.returncode == 0:
            return proc.stdout
    except OSError:
        pass
    return ""


async def _load_latest_compliance_report(
    db_shim: InMemoryDatabaseShim,
    storage: InMemoryObjectStorage,
    round_id: int,
) -> ComplianceCheckReport | None:
    matching = [
        c
        for c in db_shim.compliance_checks
        if c["round_id"] == round_id and c["uri"] in storage.objects
    ]
    if not matching:
        return None
    uri = matching[-1]["uri"]
    raw = await storage.get(uri)
    return ComplianceCheckReport.model_validate_json(raw.decode("utf-8"))


async def _load_latest_plan_text(
    db_shim: InMemoryDatabaseShim,
    storage: InMemoryObjectStorage,
    round_id: int,
) -> str:
    matching = [
        p
        for p in db_shim.terraform_plans
        if p["round_id"] == round_id and p["uri"] in storage.objects
    ]
    if not matching:
        return ""
    plan_only = [
        p
        for p in matching
        if storage.objects[p["uri"]].metadata.get("type") == "plan"
    ]
    chosen = plan_only[-1] if plan_only else matching[-1]
    raw = await storage.get(chosen["uri"])
    return raw.decode("utf-8", errors="replace")
