# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Callable

from src.domains.entities import History, SessionContext
from src.domains.exceptions import (
    GenerationDeclinedError,
    ValidationLoopExceededError,
)
from src.domains.interfaces import IFileSystem
from src.domains.interfaces.git_interface import IGit
from src.domains.services import ArtifactStorageService, SessionService
from src.domains.services.llm_service import LLMOrchestrationService
from src.domains.services.template_service import TemplateOrchestrationService
from src.domains.services.tool_service import ToolOrchestrationService
from src.domains.dto import ToolResultDTO, ValidationResultDTO
from src.domains.value_objects import Conventions
from src.shared.constants import (
    ContentType,
    OperationType,
    PromptsLibrary,
    SessionStatus,
    ToolContext,
)
from src.shared.logger import logging
from src.shared.exceptions import ExceptionHandler


@dataclass
class ValidationState:
    max_tries: int
    count: int


class TerraformValidationService:
    def __init__(
        self,
        git: IGit,
        files: IFileSystem,
        session_service: SessionService,
        template_service: TemplateOrchestrationService,
        llm_service: LLMOrchestrationService,
        tool_orchestration_service: ToolOrchestrationService,
        artifact_service: ArtifactStorageService,
    ):
        self.__git = git
        self.__files = files
        self.__session_svc = session_service
        self.__template_svc = template_service
        self.__llm_svc = llm_service
        self.__tool_orchestration = tool_orchestration_service
        self.__artifact_svc = artifact_service

    async def __has_working_tree_changes(self) -> bool:
        return bool(
            await self.__git.get_changed_files(working_tree=True, diff_filter="AMD")
            or await self.__git.get_untracked_files()
        )

    async def __upload_changed_files(self, ctx: SessionContext) -> None:
        async def __upload(name: str, content: str, **metadata: str) -> None:
            _ = await self.__artifact_svc.store_code_change(
                session_id=ctx.id,
                round_id=ctx.round_id,
                file_name=name,
                content=content,
                content_type=ContentType.TEXT,
                metadata=metadata,
            )

        tracked_file_names: list[str] = await self.__git.get_changed_files(
            working_tree=True,
            diff_filter="AMD",
        )
        for name in tracked_file_names:
            content = await self.__git.show_diff(
                working_tree=True,
                full_content=True,
                file_path=name,
            )
            await __upload(name, content, new_file="false")

        untracked_file_names: list[str] = await self.__git.get_untracked_files()
        for name in untracked_file_names:
            try:
                content = self.__files.read_file(name)
            except ExceptionHandler as e:
                logging.warning(f"Error reading file '{name}': {e.message}")
                continue
            await __upload(name, content, new_file="true")

    async def generate_and_validate[T: ValidationResultDTO](
        self,
        q: str,
        ctx: SessionContext,
        *,
        validator: Callable[[History], Awaitable[T]],
        conventions: Conventions,
        operation_type: OperationType,
        max_iterations: int,
        refine_feedback: Callable[[str], Awaitable[str]] | None = None,
    ) -> T:
        """
        Execute the terraform generation and validation cycle using tool calls

        :param query: User query
        :param history: task conversation history
        :param validator: checks each attempt; its feedback is the next query
        :param max_iterations: attempts before giving up, defaults to
            ``orchestration.max_validation_iteration``
        :param refine_feedback: rewrites a failed attempt's feedback before
            it becomes the next query
        :return: the validator result of the last attempt, which succeeded
        :raises ValidationLoopExceededError: carrying the last attempt's result
        :raises GenerationDeclinedError: the generator declined without
            editing a file, or the validator found nothing to validate
        """
        first_q = q
        local_history = ctx.history.deepcopy()
        result: T | None = None
        for i in range(max_iterations):
            logging.debug(f"Validation service {i + 1}/{max_iterations}")
            _ = await self.__session_svc.update_status(
                msg=q,
                prompt=await self.__template_svc.render(PromptsLibrary.STATUS_UPDATE),
                status=SessionStatus.GENERATING,
                history=local_history,
            )

            task_complete: ToolResultDTO = await self.__llm_svc.generate(
                query=q,
                tools=self.__tool_orchestration.get_available_tools(
                    contexts=[
                        ToolContext.EXTERNAL_INFORMATION,
                        ToolContext.FILE_OPERATIONS,
                        ToolContext.WORKSPACE_INSPECTION,
                    ]
                ),
                sentinel_tool=self.__tool_orchestration.get_sentinel_tool(
                    context=ToolContext.GENERAL_TASK_COMPLETION,
                ),
                prompt=await self.__template_svc.render(
                    prompt=PromptsLibrary.IAC_GENERATOR,
                    operation_type=operation_type,
                    resources=conventions.templates,
                    abbreviations=conventions.abbreviations,
                ),
                history=local_history,
            )

            summary = task_complete.result.get("summary")
            local_history.append_turn(q, summary)

            if (
                task_complete.result.get("status") is False
                and not await self.__has_working_tree_changes()
            ):
                ctx.history.append_turn(first_q, summary)
                raise GenerationDeclinedError(
                    message=summary or "The request was declined.",
                    error_code=422,
                )

            await self.__upload_changed_files(ctx)
            await self.__git.commit_and_push(ctx.branch_name)

            _ = await self.__session_svc.update_status(
                msg="Waiting for infrastructure as code to be validated.",
                prompt=await self.__template_svc.render(PromptsLibrary.STATUS_UPDATE),
                status=SessionStatus.VALIDATING,
                history=local_history,
            )
            try:
                result = await validator(local_history)
            except GenerationDeclinedError:
                ctx.history.append_turn(first_q, summary)
                raise
            if result.stdout:
                _ = await self.__artifact_svc.store_terraform_plan(
                    session_id=ctx.id,
                    round_id=ctx.round_id,
                    targets=result.targets,
                    content=result.stdout,
                    content_type=ContentType.TEXT,
                    metadata={"type": "plan"},
                )

            if result.ok:
                ctx.history.append_turn(
                    first_q, local_history.get_last_turn().assistant
                )
                return result
            q = (
                await refine_feedback(result.feedback)
                if refine_feedback
                else result.feedback
            )

        raise ValidationLoopExceededError(
            message="Validation loop exceeded.",
            error_code=422,
            result=result,
        )
