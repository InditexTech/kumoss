# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from src.domains.entities.history import History
from src.domains.exceptions import GenerationDeclinedError
from src.domains.interfaces.git_interface import IGit
from src.domains.services.llm_service import LLMOrchestrationService
from src.domains.services.template_service import TemplateOrchestrationService
from src.domains.services.tool_service import ToolOrchestrationService
from src.domains.dto import ToolDefinitionDTO, ToolResultDTO
from src.domains.value_objects import Conventions
from src.shared.constants import TargetGenerationMode, ToolContext, PromptsLibrary
from src.shared.exceptions import ExceptionHandler


class TerraformTargetService:
    def __init__(
        self,
        tool_service: ToolOrchestrationService,
        llm_service: LLMOrchestrationService,
        template_service: TemplateOrchestrationService,
        git: IGit,
    ):
        self.__git = git
        self.__tool_svc = tool_service
        self.__llm_svc = llm_service
        self.__template_svc = template_service

    async def generate_session(self, history: History) -> list[str]:
        """Targets of the session's changes, never empty.

        An empty target list would plan the whole root module, so it is
        never returned: a branch with no change leaves nothing to plan, and
        targets missing for real changes are asked for once more, naming
        the changed files, before giving up.

        :raises GenerationDeclinedError: the session branch has no change
        :raises ExceptionHandler: no target could be attributed to the changes
        """
        if targets := await self.__generate_session(history):
            return targets
        changed = await self.__git.get_changed_files(
            working_tree=False, diff_filter="AMD"
        )
        if not changed:
            raise GenerationDeclinedError(
                message="No infrastructure code was changed, so there is nothing to plan.",
                error_code=422,
            )
        if targets := await self.__generate_session(
            history,
            query="Generate the relevant Terraform targets. "
            + "The session changed these files: "
            + ", ".join(changed),
        ):
            return targets
        raise ExceptionHandler(
            message="No Terraform target could be found for the changed files: "
            + ", ".join(changed),
            error_code=500,
        )

    async def __generate_session(
        self, history: History, query: str | None = None
    ) -> list[str]:
        tools_definition: list[ToolDefinitionDTO] = self.__tool_svc.get_available_tools(
            contexts=[ToolContext.WORKSPACE_INSPECTION]
        )
        response: ToolResultDTO = await self.__llm_svc.generate(
            query=query or "Generate the relevant Terraform targets.",
            tools=tools_definition,
            sentinel_tool=self.__tool_svc.get_sentinel_tool(
                ToolContext.TARGET_GENERATOR
            ),
            prompt=await self.__template_svc.render(
                PromptsLibrary.TARGET_GENERATOR,
                mode=TargetGenerationMode.SESSION,
            ),
            history=history,
        )
        return response.result["targets"]

    async def generate_drift(
        self,
        query: str,
        history: History,
        conventions: Conventions,
    ) -> list[str]:

        tools_definition: list[ToolDefinitionDTO] = self.__tool_svc.get_available_tools(
            contexts=[
                ToolContext.WORKSPACE_INSPECTION,
            ]
        )
        response: ToolResultDTO = await self.__llm_svc.generate(
            query=query,
            tools=tools_definition,
            sentinel_tool=self.__tool_svc.get_sentinel_tool(
                ToolContext.TARGET_GENERATOR
            ),
            prompt=await self.__template_svc.render(
                prompt=PromptsLibrary.TARGET_GENERATOR,
                mode=TargetGenerationMode.DRIFT,
                resources=conventions.templates,
            ),
            history=history,
        )
        return response.result["targets"]
