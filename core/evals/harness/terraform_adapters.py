# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Evaluation ``ITerraform`` adapters for offline HCL and IaC-sidecar validation modes.

- ``OfflineHclTerraform`` parses every ``.tf`` file in the workspace with
  ``python-hcl2`` (zero network, zero sidecar, zero cloud credentials).
- ``IacValidateTerraform`` calls the ``iac`` sidecar's ``init`` and ``validate``
  endpoints only (zero cloud credentials required for any provider).
- Full ``iac_plan`` mode delegates directly to the production ``Terraform``
  adapter built by ``ApplicationFactory``.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, final, override
from uuid import UUID

import hcl2
import httpx
from lark.exceptions import LarkError
from src.clients.iac.api.init import init as init_op
from src.clients.iac.api.jobs import get_job as get_job_op
from src.clients.iac.api.validate import validate as validate_op
from src.clients.iac.client import AuthenticatedClient
from src.clients.iac.models.env import Env
from src.clients.iac.models.init_request import InitRequest
from src.clients.iac.models.job import Job
from src.clients.iac.models.job_accepted import JobAccepted
from src.clients.iac.models.job_status import JobStatus
from src.clients.iac.models.operation_result import OperationResult
from src.clients.iac.models.problem import Problem
from src.clients.iac.models.validate_request import ValidateRequest
from src.clients.iac.types import UNSET, Unset
from src.domains.dto import (
    TerraformApplyDTO,
    TerraformDiscoveryDTO,
    TerraformDriftDTO,
    TerraformImportResourceDTO,
    TerraformPlanDTO,
)
from src.domains.interfaces.git_interface import IGit
from src.domains.interfaces.terraform_interface import ITerraform
from src.domains.services.tracer_service import trace_terraform
from src.domains.value_objects import PlanRef, ProviderScope
from src.infrastructure.terraform.backend import TerraformBackend
from src.shared.config import system_config
from src.shared.config.system_config import IacServiceConfig
from src.shared.constants import SCOPE_BINDINGS
from src.shared.exceptions import ExceptionHandler


class OfflineHclTerraform(ITerraform):
    """Offline ``ITerraform`` validating workspace ``.tf`` files with ``hcl2.load()``."""

    def __init__(self, workspace_path: Path, git: IGit) -> None:
        self._workspace_path: Path = workspace_path
        self._git: IGit = git

    @trace_terraform
    @override
    async def plan(self, targets: list[str]) -> TerraformPlanDTO:
        tf_files = sorted(
            p
            for p in self._workspace_path.rglob("*.tf")
            if ".terraform" not in p.parts and ".git" not in p.parts
        )
        if not tf_files:
            return TerraformPlanDTO(
                ok=False,
                feedback="No .tf files found in the workspace.",
                stdout="",
                targets=targets,
                plan=None,
            )

        errors: list[str] = []
        for path in tf_files:
            rel = path.relative_to(self._workspace_path).as_posix()
            try:
                with path.open("r", encoding="utf-8") as fh:
                    _ = hcl2.load(fh)
            except (LarkError, OSError, ValueError, TypeError) as exc:
                errors.append(f"{rel}: {exc}")

        if errors:
            return TerraformPlanDTO(
                ok=False,
                feedback="HCL syntax validation failed:\n" + "\n".join(errors),
                stdout="",
                targets=targets,
                plan=None,
            )

        stdout = (
            f"Offline HCL validation passed for {len(tf_files)} file(s): "
            + ", ".join(
                p.relative_to(self._workspace_path).as_posix() for p in tf_files
            )
        )
        commit = await self._git.get_workspace_revision()
        return TerraformPlanDTO(
            ok=True,
            feedback="",
            stdout=stdout,
            targets=targets,
            plan=PlanRef(
                workspace=self._workspace_path,
                plan_file=system_config.paths.session_plan_filename,
                targets=tuple(targets),
                commit=commit,
                stdout=stdout,
            ),
        )

    @trace_terraform
    @override
    async def drift(self, plan: PlanRef) -> TerraformDriftDTO:
        return TerraformDriftDTO(
            in_sync=True,
            drift="",
            feedback="",
            stdout=plan.stdout,
            plan=plan,
            plan_json={"format_version": "1.2", "resource_changes": []},
        )

    @override
    async def apply(self) -> TerraformApplyDTO:
        return TerraformApplyDTO(
            ok=False, stdout="", feedback="apply is not supported in offline_hcl mode"
        )

    @override
    async def state_resource_ids(self) -> TerraformDiscoveryDTO:
        return TerraformDiscoveryDTO(resource_ids=[])

    @override
    async def scope_resource_ids(self, scope: ProviderScope) -> TerraformDiscoveryDTO:
        _ = scope
        return TerraformDiscoveryDTO(resource_ids=[])

    @override
    async def import_resource(
        self, address: str, resource_id: str
    ) -> TerraformImportResourceDTO:
        _ = (address, resource_id)
        return TerraformImportResourceDTO(
            ok=False, stdout="", feedback="import is not supported in offline_hcl mode"
        )


class IacValidateTerraform(ITerraform):
    """Calls the ``iac`` sidecar's ``init`` and ``validate`` endpoints without ``plan``."""

    def __init__(
        self,
        workspace_path: Path,
        git: IGit,
        scopes: Sequence[ProviderScope],
        backend: TerraformBackend | None = None,
    ) -> None:
        self._workspace_path: Path = workspace_path
        self._git: IGit = git
        self._backend: TerraformBackend | None = backend
        scoped = [
            (SCOPE_BINDINGS[p.provider], p.scope_id)
            for p in scopes
            if p.scope_id and p.provider in SCOPE_BINDINGS
        ]
        self._env: dict[str, str] = {
            b.name: scope_id for b, scope_id in scoped if b.kind == "env"
        }
        self._initialized: bool = False

    @trace_terraform
    @override
    async def plan(self, targets: list[str]) -> TerraformPlanDTO:
        cfg = system_config.services.iac
        client = AuthenticatedClient(
            base_url=cfg.endpoint,
            token=cfg.token,
            timeout=httpx.Timeout(cfg.timeout),
        )
        try:
            async with client as c:
                init_err = await self._ensure_init(c, cfg)
                if init_err is not None:
                    return TerraformPlanDTO(
                        ok=False,
                        feedback=init_err.stderr or "terraform init failed",
                        stdout=init_err.stdout,
                        targets=targets,
                        plan=None,
                    )

                val_res = await self._run_op(
                    c,
                    validate_op,
                    ValidateRequest(
                        workspace_path=self._workspace_path.as_posix(),
                        env=self._env_field(),
                    ),
                    cfg,
                )
                if val_res.exit_code != 0 and _needs_reinit(val_res):
                    self._initialized = False
                    init_err = await self._ensure_init(c, cfg)
                    if init_err is not None:
                        return TerraformPlanDTO(
                            ok=False,
                            feedback=init_err.stderr or "terraform init failed",
                            stdout=init_err.stdout,
                            targets=targets,
                            plan=None,
                        )
                    val_res = await self._run_op(
                        c,
                        validate_op,
                        ValidateRequest(
                            workspace_path=self._workspace_path.as_posix(),
                            env=self._env_field(),
                        ),
                        cfg,
                    )
        except httpx.TimeoutException as exc:
            raise ExceptionHandler(f"IaC service timed out: {exc}", 504) from exc
        except httpx.RequestError as exc:
            raise ExceptionHandler(f"IaC service unreachable: {exc}", 502) from exc

        if val_res.exit_code != 0:
            return TerraformPlanDTO(
                ok=False,
                feedback=val_res.stderr
                or val_res.stdout
                or "terraform validate failed",
                stdout=val_res.stdout,
                targets=targets,
                plan=None,
            )

        commit = await self._git.get_workspace_revision()
        stdout = val_res.stdout or "Success! The configuration is valid."
        return TerraformPlanDTO(
            ok=True,
            feedback="",
            stdout=stdout,
            targets=targets,
            plan=PlanRef(
                workspace=self._workspace_path,
                plan_file=system_config.paths.session_plan_filename,
                targets=tuple(targets),
                commit=commit,
                stdout=stdout,
            ),
        )

    @trace_terraform
    @override
    async def drift(self, plan: PlanRef) -> TerraformDriftDTO:
        return TerraformDriftDTO(
            in_sync=True,
            drift="",
            feedback="",
            stdout=plan.stdout,
            plan=plan,
            plan_json={"format_version": "1.2", "resource_changes": []},
        )

    @override
    async def apply(self) -> TerraformApplyDTO:
        return TerraformApplyDTO(
            ok=False, stdout="", feedback="apply is not supported in iac_validate mode"
        )

    @override
    async def state_resource_ids(self) -> TerraformDiscoveryDTO:
        return TerraformDiscoveryDTO(resource_ids=[])

    @override
    async def scope_resource_ids(self, scope: ProviderScope) -> TerraformDiscoveryDTO:
        _ = scope
        return TerraformDiscoveryDTO(resource_ids=[])

    @override
    async def import_resource(
        self, address: str, resource_id: str
    ) -> TerraformImportResourceDTO:
        _ = (address, resource_id)
        return TerraformImportResourceDTO(
            ok=False, stdout="", feedback="import is not supported in iac_validate mode"
        )

    def _env_field(self) -> Env | Unset:
        return Env.from_dict(self._env) if self._env else UNSET

    async def _ensure_init(
        self, client: AuthenticatedClient, cfg: IacServiceConfig
    ) -> OperationResult | None:
        if self._initialized:
            return None
        init_res = await self._run_op(
            client,
            init_op,
            InitRequest(
                workspace_path=self._workspace_path.as_posix(),
                env=self._env_field(),
            ),
            cfg,
        )
        if init_res.exit_code != 0:
            return init_res
        self._initialized = True
        return None

    async def _run_op(
        self,
        client: AuthenticatedClient,
        submit_module: ModuleType,
        body: InitRequest | ValidateRequest,
        cfg: IacServiceConfig,
    ) -> OperationResult:
        op_name = submit_module.__name__.rsplit(".", 1)[-1]
        accepted = await submit_module.asyncio(client=client, body=body)
        if not isinstance(accepted, JobAccepted):
            raise ExceptionHandler(
                f"IaC service did not accept the {op_name} job: {accepted!r}", 502
            )
        job = await self._poll_job(client, accepted.job_id, cfg)
        if job.status is JobStatus.FAILED:
            raise ExceptionHandler(
                f"IaC {op_name} job failed on the service: {_problem_text(job.error)}",
                502,
            )
        if not isinstance(job.result, OperationResult):
            raise ExceptionHandler(
                f"IaC service returned unexpected result: {job.result!r}", 502
            )
        return job.result

    async def _poll_job(
        self,
        client: AuthenticatedClient,
        job_id: UUID,
        cfg: IacServiceConfig,
    ) -> Job:
        deadline = time.monotonic() + cfg.job_timeout
        while True:
            job = await get_job_op.asyncio(job_id=job_id, client=client)
            if not isinstance(job, Job):
                raise ExceptionHandler(
                    f"IaC service lost or rejected job {job_id}: {job!r}", 502
                )
            if job.status in (JobStatus.SUCCEEDED, JobStatus.FAILED):
                return job
            if time.monotonic() >= deadline:
                raise ExceptionHandler(
                    f"IaC job {job_id} timed out after {cfg.job_timeout:.0f}s", 504
                )
            await asyncio.sleep(cfg.job_poll_interval)


def _needs_reinit(res: OperationResult) -> bool:
    return "terraform init" in f"{res.stderr}\n{res.stdout}".lower()


def _problem_text(error: Problem | Unset | None) -> str:
    if not isinstance(error, Problem):
        return repr(error)
    if error.detail and error.detail is not UNSET:
        return f"{error.title}: {error.detail}"
    return error.title


@final
class RecordingTerraformProxy(ITerraform):
    """Thin ``ITerraform`` proxy capturing ``plan_json`` from ``drift()`` calls."""

    def __init__(self, inner: ITerraform) -> None:
        self._inner: ITerraform = inner
        self.last_plan_json: dict[str, Any] | None = None

    @override
    async def plan(self, targets: list[str]) -> TerraformPlanDTO:
        return await self._inner.plan(targets)

    @override
    async def drift(self, plan: PlanRef) -> TerraformDriftDTO:
        res = await self._inner.drift(plan)
        if res.plan_json is not None:
            self.last_plan_json = res.plan_json
        return res

    @override
    async def apply(self) -> TerraformApplyDTO:
        return await self._inner.apply()

    @override
    async def state_resource_ids(self) -> TerraformDiscoveryDTO:
        return await self._inner.state_resource_ids()

    @override
    async def scope_resource_ids(self, scope: ProviderScope) -> TerraformDiscoveryDTO:
        return await self._inner.scope_resource_ids(scope)

    @override
    async def import_resource(
        self, address: str, resource_id: str
    ) -> TerraformImportResourceDTO:
        return await self._inner.import_resource(address, resource_id)
