# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Factory assembling Kumoss services wired with evaluation shims and model overrides."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, final, override
from uuid import uuid4

from litellm.router import Router
from src.application.factory import ApplicationFactory
from src.application.services import (
    ReportService,
    RequestsFilterService,
    TerraformDriftService,
)
from src.application.use_cases import TerraformCRUDHandler
from src.domains.entities.session import SessionContext
from src.domains.interfaces import ILLMProvider, ITerraform
from src.domains.services import (
    ArtifactStorageService,
    ComplianceCheckService,
    LLMOrchestrationService,
    TaskService,
    TemplateOrchestrationService,
    TerraformTargetService,
    TerraformValidationService,
    ToolOrchestrationService,
)
from src.domains.value_objects import ProviderScope
from src.infrastructure.external.search_summarizer_service import (
    SearchResultsSummarizer,
)
from src.infrastructure.filesystem import FileSystemUtils, GitUtils
from src.infrastructure.llm._litellm import LiteLLMAdapter
from src.infrastructure.policy import OpaPolicyEngine
from src.infrastructure.templates.template_adapter import TemplateAdapter
from src.infrastructure.tools import ToolRegistryWorkspace
from src.shared.config import system_config
from src.shared.constants import OperationType

from evals.evaluators.llm_judge import LLMJudgeEvaluator
from evals.harness.db_shim import (
    EvalSessionService,
    EvalWorkspaceService,
    InMemoryObjectStorage,
)
from evals.harness.recording_tracer import (
    EvalToolOrchestrationService,
    SubInferenceLLMWrapper,
)
from evals.harness.terraform_adapters import (
    IacValidateTerraform,
    OfflineHclTerraform,
    RecordingTerraformProxy,
)
from evals.models import ScenarioSpec, TerraformMode


@final
class EvalToolRegistryWorkspace(ToolRegistryWorkspace):
    """Workspace tool registry with optional deterministic offline stubs."""

    def __init__(
        self,
        filesystem: FileSystemUtils,
        git: GitUtils,
        summarizer: SearchResultsSummarizer,
        *,
        offline_tools: bool = False,
    ) -> None:
        self._offline_tools: bool = offline_tools
        super().__init__(filesystem=filesystem, git=git, summarizer=summarizer)

    @override
    def _handlers(self) -> dict[str, Callable[[dict[str, Any]], Any]]:
        handlers = super()._handlers()
        if self._offline_tools:
            handlers["web_search"] = self._offline_web_search
            handlers["terraform_docs"] = self._offline_terraform_docs
        return handlers

    @staticmethod
    async def _offline_web_search(parameters: dict[str, Any]) -> dict[str, Any]:
        return {
            "query": parameters["query"],
            "result": (
                "Web search is disabled in offline evaluation mode (--offline-tools). "
                + "Rely on workspace files and prompt guidelines; do NOT retry web_search."
            ),
        }

    @staticmethod
    async def _offline_terraform_docs(parameters: dict[str, Any]) -> dict[str, Any]:
        return {
            "provider": parameters["provider"],
            "version": parameters.get("version"),
            "resource_type": parameters["resource_type"],
            "section": parameters.get("section") or "full",
            "result": (
                "Terraform Registry lookup is disabled in offline evaluation mode "
                + "(--offline-tools). Rely on workspace provider constraints and prompt "
                + "guidelines; do NOT retry terraform_docs."
            ),
        }


@dataclass(frozen=True)
class EvalRunConfig:
    """Runtime configuration for an evaluation run."""

    prompt_source: str = "seed"
    main_model: str = ""
    small_model: str = ""
    judge_model: str = ""
    enable_judge: bool = True
    terraform_mode_override: str = "scenario"
    skip_status_llm: bool = True
    offline_tools: bool = False
    langfuse_mode: str = "auto"
    run_name: str = ""
    concurrency: int = 2
    keep_workspaces: bool = False

    @property
    def resolved_main_model(self) -> str:
        return self.main_model or system_config.llm.model

    @property
    def resolved_small_model(self) -> str:
        return self.small_model or system_config.llm.small_model

    @property
    def resolved_judge_model(self) -> str:
        return self.judge_model or self.resolved_main_model


@dataclass
class EvalServiceBundle:
    """All wired Kumoss services and shims for a single scenario invocation."""

    ctx: SessionContext
    storage: InMemoryObjectStorage
    workspace_svc: EvalWorkspaceService
    session_svc: EvalSessionService
    llm_svc: LLMOrchestrationService
    tool_svc: ToolOrchestrationService
    template_svc: TemplateOrchestrationService
    requests_filter_svc: RequestsFilterService
    compliance_svc: ComplianceCheckService
    task_svc: TaskService
    report_svc: ReportService
    target_svc: TerraformTargetService
    validation_svc: TerraformValidationService
    terraform_svc: RecordingTerraformProxy
    crud_handler: TerraformCRUDHandler


def build_eval_router(models: Sequence[str]) -> Router:
    """Build a LiteLLM Router covering configured models plus any CLI overrides."""
    entries: list[dict[str, Any]] = list(
        system_config.llm._effective_model_list()  # pyright: ignore[reportPrivateUsage]
    )
    known = {entry.get("model_name") for entry in entries}
    for model_id in dict.fromkeys(m for m in models if m):
        if model_id not in known:
            entries.append(
                {
                    "model_name": model_id,
                    "litellm_params": {"model": model_id},
                }
            )
            known.add(model_id)
    return Router(model_list=entries)


class EvalAppFactory:
    """Builds isolated Kumoss service graphs for evaluation scenarios."""

    def __init__(
        self,
        config: EvalRunConfig,
        *,
        main_llm_provider: ILLMProvider | None = None,
        small_llm_provider: ILLMProvider | None = None,
        judge_llm_provider: ILLMProvider | None = None,
    ) -> None:
        self._config: EvalRunConfig = config
        self._main_override: ILLMProvider | None = main_llm_provider
        self._small_override: ILLMProvider | None = small_llm_provider
        self._judge_override: ILLMProvider | None = judge_llm_provider
        self._router: Router | None = None

    def _get_router(self) -> Router:
        if self._router is None:
            self._router = build_eval_router(
                [
                    self._config.resolved_main_model,
                    self._config.resolved_small_model,
                    self._config.resolved_judge_model,
                ]
            )
        return self._router

    def _make_llm(self, model_id: str, *, temperature: float) -> ILLMProvider:
        return LiteLLMAdapter(
            model=model_id,
            temperature=temperature,
            max_tokens=system_config.llm.max_output_tokens,
            timeout=system_config.llm.timeout,
            router=self._get_router(),
        )

    def build_judge_evaluator(self) -> LLMJudgeEvaluator:
        provider = self._judge_override or self._make_llm(
            self._config.resolved_judge_model, temperature=0.0
        )
        return LLMJudgeEvaluator(judge_llm_provider=provider)

    def build_context(
        self, spec: ScenarioSpec, repo_dir: Path, branch_name: str
    ) -> SessionContext:
        session_id = uuid4()
        repo_uri = (
            f"https://github.com/inditextech/kumoss-eval-{spec.id}-{session_id.hex[:8]}.git"
        )
        user_queries = list(spec.context.user_queries)
        if not user_queries and spec.query and spec.target != "crud_end_to_end":
            user_queries = [spec.query]
        ctx = SessionContext(
            id=session_id,
            user_id="kumoss-eval",
            round_id=1,
            repo_uri=repo_uri,
            providers=tuple(
                ProviderScope(p.provider, p.scope_id) for p in spec.context.providers
            ),
            branch_name=branch_name,
            root_module_path=".",
            operation_type=OperationType(spec.context.operation),
            history=list(spec.context.history),
            chat_history=[],
            user_queries=user_queries,
        )
        ctx.set_call_dir(repo_dir)
        return ctx

    def effective_terraform_mode(self, spec: ScenarioSpec) -> TerraformMode:
        override = self._config.terraform_mode_override
        if override in ("offline_hcl", "iac_validate", "iac_plan"):
            return override  # type: ignore[return-value]
        return spec.context.terraform_mode

    def build_bundle(
        self, spec: ScenarioSpec, repo_dir: Path, branch_name: str
    ) -> EvalServiceBundle:
        ctx = self.build_context(spec, repo_dir, branch_name)
        file_utils = FileSystemUtils(root=repo_dir)
        git_utils = GitUtils(
            uri=ctx.repo_uri,
            git_provider=system_config.git.provider,
            cwd=repo_dir,
        )

        storage = InMemoryObjectStorage()
        artifact_svc = ArtifactStorageService(storage)

        main_llm = self._main_override or self._make_llm(
            self._config.resolved_main_model,
            temperature=system_config.llm.temperature,
        )
        small_llm = self._small_override or self._make_llm(
            self._config.resolved_small_model,
            temperature=system_config.llm.temperature,
        )

        template_adapter = TemplateAdapter(
            providers=ctx.provider_types,
            cwd=repo_dir.as_posix(),
        )
        summarizer_llm = SubInferenceLLMWrapper(
            self._small_override
            or self._make_llm(self._config.resolved_small_model, temperature=0.5)
        )
        summarizer = SearchResultsSummarizer(
            llm=summarizer_llm,
            templates=template_adapter,
        )
        tool_svc = EvalToolOrchestrationService(
            tool_registry=EvalToolRegistryWorkspace(
                filesystem=file_utils,
                git=git_utils,
                summarizer=summarizer,
                offline_tools=self._config.offline_tools,
            )
        )
        llm_svc = LLMOrchestrationService(
            main_llm_provider=main_llm,
            small_llm_provider=small_llm,
            tool_service=tool_svc,
        )
        template_svc = TemplateOrchestrationService(
            templates=template_adapter,
            llm_service=llm_svc,
            tool_service=tool_svc,
        )
        session_svc = EvalSessionService(
            llm_service=llm_svc,
            session_context=ctx,
            template_service=template_svc,
            skip_status_llm=self._config.skip_status_llm,
        )
        requests_filter_svc = RequestsFilterService(
            second_llm_service=llm_svc,
            tool_service=tool_svc,
            template_service=template_svc,
            session_service=session_svc,
        )
        compliance_svc = ComplianceCheckService(
            tool_service=tool_svc,
            llm_service=llm_svc,
            template_service=template_svc,
            artifact_service=artifact_svc,
            policy_engine=OpaPolicyEngine(),
        )
        task_svc = TaskService(
            llm_service=llm_svc,
            template_service=template_svc,
            tool_service=tool_svc,
        )
        report_svc = ReportService(
            second_llm_service=llm_svc,
            tool_service=tool_svc,
            template_service=template_svc,
            session_service=session_svc,
            artifact_service=artifact_svc,
        )
        target_svc = TerraformTargetService(
            tool_service=tool_svc,
            llm_service=llm_svc,
            template_service=template_svc,
        )
        validation_svc = TerraformValidationService(
            git=git_utils,
            files=file_utils,
            session_service=session_svc,
            template_service=template_svc,
            llm_service=llm_svc,
            tool_orchestration_service=tool_svc,
            artifact_service=artifact_svc,
        )

        tf_mode = self.effective_terraform_mode(spec)
        terraform_svc = self._build_terraform(ctx, repo_dir, git_utils, tf_mode)

        drift_svc = TerraformDriftService(
            session_context=ctx,
            session_service=session_svc,
            validation_service=validation_svc,
            terraform_service=terraform_svc,
            split_service=task_svc,
            artifact_service=artifact_svc,
        )
        workspace_svc = EvalWorkspaceService(repo_dir=repo_dir)
        crud_handler = TerraformCRUDHandler(
            session_ctx=ctx,
            session_service=session_svc,
            terraform_service=terraform_svc,
            validation_service=validation_svc,
            template_service=template_svc,
            requests_filter_service=requests_filter_svc,
            report_service=report_svc,
            target_service=target_svc,
            drift_service=drift_svc,
            compliance_service=compliance_svc,
            workspace_service=workspace_svc,
        )

        return EvalServiceBundle(
            ctx=ctx,
            storage=storage,
            workspace_svc=workspace_svc,
            session_svc=session_svc,
            llm_svc=llm_svc,
            tool_svc=tool_svc,
            template_svc=template_svc,
            requests_filter_svc=requests_filter_svc,
            compliance_svc=compliance_svc,
            task_svc=task_svc,
            report_svc=report_svc,
            target_svc=target_svc,
            validation_svc=validation_svc,
            terraform_svc=terraform_svc,
            crud_handler=crud_handler,
        )

    @staticmethod
    def _build_terraform(
        ctx: SessionContext,
        repo_dir: Path,
        git_utils: GitUtils,
        mode: TerraformMode,
    ) -> RecordingTerraformProxy:
        inner: ITerraform
        if mode == "offline_hcl":
            inner = OfflineHclTerraform(workspace_path=repo_dir, git=git_utils)
        elif mode == "iac_validate":
            inner = IacValidateTerraform(
                workspace_path=repo_dir,
                git=git_utils,
                scopes=ctx.providers,
            )
        else:
            inner = ApplicationFactory(ctx)._get_terraform_provider(  # pyright: ignore[reportPrivateUsage]
                repo_dir
            )
        return RecordingTerraformProxy(inner)
