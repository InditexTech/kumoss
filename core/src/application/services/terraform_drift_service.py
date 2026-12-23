# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from src.domains.dto import TerraformDriftDTO, TerraformPlanDTO
from src.domains.entities import History, SessionContext
from src.domains.exceptions import (
    UncompletedSessionException,
    UnfinisedTaskInferenceException,
)
from src.domains.interfaces import ITerraform
from src.domains.services import (
    ArtifactStorageService,
    SessionService,
    TaskService,
    TerraformValidationService,
)
from src.domains.value_objects import Conventions, PlanRef
from src.shared.config import system_config
from src.shared.constants import (
    ContentType,
    OperationType,
    SessionStatus,
)
from src.shared.logger import logging
from src.shared.utils.plan_errors import missing_data_sources

# What follows the list of data sources in the generation query.
_MISSING_DATA_SOURCES_RULES = """
Their objects were deleted outside Terraform. The cloud is the source of truth, so align the code with it:
- Remove each data source and every reference to it. When the address ends in an instance key, or the module is called more than once, remove only the instances listed above and keep the others working.
- When a managed resource takes a value from it, drop that argument and add it to the resource's `ignore_changes`, so the deployed value stays as it is.
- Never replace the lookup with a hard-coded or placeholder value. If the code cannot do without one, leave the task uncompleted and say why.
- Change nothing else."""


class TerraformDriftService:
    def __init__(
        self,
        session_context: SessionContext,
        session_service: SessionService,
        validation_service: TerraformValidationService,
        terraform_service: ITerraform,
        split_service: TaskService,
        artifact_service: ArtifactStorageService,
    ):
        self.__ctx = session_context
        self.__session_svc = session_service
        self.__validation_svc = validation_service
        self.__terraform_svc = terraform_service
        self.__split_svc = split_service
        self.__artifact_svc = artifact_service

    async def detect_and_resolve_drift(
        self,
        plan: PlanRef | None,
        filter_session_changes: bool,
        targets: list[str],
        conventions: Conventions,
        max_iterations: int,
    ) -> TerraformDriftDTO:
        """Read drift out of a plan and reconcile it, bounded by ``max_iterations``.

        A check reads drift out of a plan rather than producing one, so
        ``plan`` is the plan to start from: a generate round hands over the
        one it just validated, which is why its pre-check costs no extra
        plan, and a dedicated drift session passes None because nothing has
        planned its workspace yet. Every reconciliation group re-plans
        through ``validator``, and the last of those is what the next
        iteration reads. An iteration whose split produced no operations
        leaves nothing behind, so the next one has no ref and plans for
        itself — which is what keeps every iteration that could have
        changed reading live state.
        """
        drift = TerraformDriftDTO.empty()
        exclusions: list[str] = []
        missing: list[str] = []

        def resolved(result: TerraformDriftDTO) -> TerraformDriftDTO:
            result.excluded = exclusions
            result.missing_data_sources = missing
            return result

        async def plan_callback(history: History) -> TerraformPlanDTO:
            return await self.__terraform_svc.plan(targets=targets)

        async def fix_query(errors: str) -> str:
            # A data source whose object is gone is drift, not broken code,
            # and the splitter is told not to invent a fix for those.
            if addresses := missing_data_sources(errors):
                query = await self.__missing_data_sources_query(addresses)
                missing.extend(a for a in addresses if a not in missing)
                return query
            return await self.__split_svc.split_errors(
                errors=errors, operation_type=OperationType.GENERATE
            )

        for i in range(max_iterations):
            logging.debug(f"Drift report no: {i + 1}/{max_iterations}")

            _ = await self.__session_svc.update_status(
                msg="Assessing drift on the targeted infrastructure.",
                status=SessionStatus.RECONCILING,
            )

            if plan is None:
                plan_result = await self.__terraform_svc.plan(targets=targets)
                if plan_result.plan is None:
                    plan_result = await self.__validation_svc.generate_and_validate(
                        q=await fix_query(plan_result.feedback),
                        ctx=self.__ctx,
                        conventions=conventions,
                        operation_type=OperationType.GENERATE,
                        validator=plan_callback,
                        max_iterations=system_config.orchestration.max_validation_iteration,
                        refine_feedback=fix_query,
                    )
                    if missing:
                        # The pull request is written from the history.
                        self.__ctx.history.append_turn(
                            "Which data sources were removed because their object "
                            + "was deleted outside Terraform?",
                            ", ".join(f"`{address}`" for address in missing),
                        )
                plan = plan_result.plan

            drift = await self.__terraform_svc.drift(plan=plan)

            if not drift.feedback:
                await self.__store_drift(drift, targets)

            if drift.in_sync:
                break

            if drift.feedback:
                logging.error(f"Drift could not be read: {drift.feedback}")
                return resolved(drift)

            operations: list[list[str]] = await self.__split_svc.split_task(
                task=drift.drift,
                operation_type=OperationType.DRIFT,
            )
            if filter_session_changes:
                operations = await self.__split_svc.filter_reconciliation(
                    operations=operations,
                )
                if not operations:
                    logging.warning(
                        "Drift pre-check completed, remaining drift corresponds to session changes"
                    )
                    return resolved(drift)

            filtered = await self.__split_svc.filter_exceptions(operations=operations)
            if filtered.excluded:
                note = filtered.explanation or "; ".join(filtered.excluded)
                logging.warning(f"Drift exception rules excluded operations: {note}")
                exclusions.append(note)
            if operations and not filtered.kept:
                logging.warning(
                    "Drift remediation stopped, every operation is covered by the "
                    + f"drift exception rules: {exclusions}"
                )
                return resolved(drift)
            operations = filtered.kept

            plan = None
            for idx, group_ops in enumerate(operations):
                logging.debug(f"Operation {idx + 1}/{len(operations)}: {group_ops}")
                try:
                    result = await self.__validation_svc.generate_and_validate(
                        q=str(group_ops),
                        ctx=self.__ctx,
                        conventions=conventions,
                        operation_type=OperationType.GENERATE,
                        validator=plan_callback,
                        max_iterations=system_config.orchestration.max_validation_iteration,
                    )
                except UnfinisedTaskInferenceException as e:
                    # One group the model could not reconcile must not abort
                    # the round: its drift stays and the re-read reports it.
                    logging.warning(
                        f"Drift group {idx + 1}/{len(operations)} left "
                        + f"unreconciled: {e.message}"
                    )
                    continue
                plan = result.plan

        if plan is not None and drift.plan is not None and plan != drift.plan:
            drift = await self.__terraform_svc.drift(plan=plan)

        if drift.in_sync:
            logging.warning("Drift pre-check completed, resources are synchronized")
        else:
            remaining = f"Drift resolution completed but issues remain: {drift.drift}"
            logging.warning(remaining)

        return resolved(drift)

    async def __missing_data_sources_query(self, addresses: list[str]) -> str:
        """The generation query that takes ``addresses`` out of the code.

        The drift exception rules apply here as to any other drift. No plan
        succeeds while a protected data source stays, so one is enough to
        end the round.
        """
        operations = [
            f"Remove the data source `{address}` from the code: the object it "
            + "reads no longer exists in the cloud."
            for address in addresses
        ]
        filtered = await self.__split_svc.filter_exceptions(operations=[operations])
        if filtered.excluded:
            message = (
                "Drift cannot be read. These data sources look up objects that no "
                + f"longer exist in the cloud: {', '.join(addresses)}. The drift "
                + "exception rules keep Kumoss from removing them: "
                + (filtered.explanation or "; ".join(filtered.excluded))
            )
            self.__ctx.history.append_turn("Reconcile the drift.", message)
            raise UncompletedSessionException(message=message, error_code=400)
        return "\n".join(operations) + "\n" + _MISSING_DATA_SOURCES_RULES

    async def __store_drift(
        self,
        drift: TerraformDriftDTO,
        targets: list[str],
    ) -> None:
        if drift.drift:
            type, content = "drift", drift.drift
        else:
            type, content = "plan", drift.stdout

        _ = await self.__artifact_svc.store_terraform_plan(
            session_id=self.__ctx.id,
            round_id=self.__ctx.round_id,
            targets=targets,
            content=content,
            content_type=ContentType.TEXT,
            metadata={"type": type},
        )
