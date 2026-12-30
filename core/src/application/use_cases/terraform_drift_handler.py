# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from collections.abc import Callable, Coroutine
from typing import Any

from src.application.services.report_service import ReportService
from src.application.services.requests_filter_service import RequestsFilterService
from src.application.services.terraform_drift_service import TerraformDriftService
from src.domains.entities.session import SessionContext
from src.domains.exceptions import RequestFilterException
from src.domains.services import (
    SessionService,
    TemplateOrchestrationService,
    TerraformTargetService,
)
from src.shared.config import system_config
from src.shared.constants import (
    PromptsLibrary,
    ReportType,
    SessionStatus,
)


class TerraformDriftHandler:
    def __init__(
        self,
        session_ctx: SessionContext,
        session_service: SessionService,
        template_service: TemplateOrchestrationService,
        requests_filter_service: RequestsFilterService,
        report_service: ReportService,
        target_service: TerraformTargetService,
        drift_service: TerraformDriftService,
    ):
        self.__session_svc = session_service
        self.__template_svc = template_service
        self.__report_svc = report_service
        self.__requests_filter_svc = requests_filter_service
        self.__target_svc = target_service
        self.__drift_svc = drift_service
        self.__ctx = session_ctx

    async def handle(
        self, q: str, is_partial: bool
    ) -> Callable[[], Coroutine[Any, Any, None]]:
        ctx = self.__ctx

        async def background_task():
            reply: str | None = None
            try:
                _ = await self.__session_svc.update_status(
                    msg=q,
                    prompt=await self.__template_svc.render(
                        PromptsLibrary.STATUS_UPDATE
                    ),
                    status=SessionStatus.FILTERING,
                    history=ctx.history,
                )
                targets = []
                if is_partial:
                    await self.__requests_filter_svc.filter(
                        q, ctx.history, ctx.operation
                    )

                conventions = await self.__template_svc.compose_template(q, ctx.history)

                if is_partial:
                    targets = await self.__target_svc.generate_drift(
                        query=q, history=ctx.history, conventions=conventions
                    )

                drift = await self.__drift_svc.detect_and_resolve_drift(
                    plan=None,
                    filter_session_changes=False,
                    targets=targets,
                    conventions=conventions,
                    max_iterations=system_config.orchestration.max_drift_reports,
                )
                content: str = (
                    "The drift remediation round has finished. Report the "
                    "reconciliation from the changes on the session branch."
                )
                if not drift.in_sync:
                    content += (
                        "\n\nUnreconciled drift. Please note, the plan still "
                        f"shows this drift: {drift.feedback or drift.drift}"
                    )
                if drift.excluded:
                    content += (
                        "\n\nWhitelisted exceptions. Please note, this drift was "
                        + "left unreconciled on purpose, covered by the drift "
                        + "exception rules:\n"
                        + "\n".join(drift.excluded)
                    )

                if drift.missing_data_sources:
                    content += (
                        "\n\nRemoved data sources. Please note, the objects these "
                        + "data sources read were deleted outside Terraform, so "
                        + "they were taken out of the code:\n"
                        + "\n".join(drift.missing_data_sources)
                    )

                _ = await self.__report_svc.generate_report(
                    ctx=ctx,
                    type=ReportType.DRIFT,
                    content=content,
                )
            except RequestFilterException as e:
                reply = e.message
                raise
            finally:
                await self.__session_svc.save(q, reply)

        return background_task
