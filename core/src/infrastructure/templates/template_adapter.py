# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from collections.abc import Sequence
from typing import Any, Literal, final, override

from src.domains.interfaces.template_interface import ITemplate
from src.infrastructure.exceptions import PromptFetchError
from src.infrastructure.templates._fetcher import remote_fetcher
from src.infrastructure.templates.jinja_env import jinja_environment
from src.shared.config import system_config
from src.shared.constants import (
    OperationType,
    ReportType,
    TargetGenerationMode,
)
from src.shared.logger import logging


@final
class TemplateAdapter(ITemplate):
    _get_template = jinja_environment.get_template
    _core: str = "base_layouts/core/"
    _message: str = "base_layouts/messages/"
    _providers: tuple[str, ...]

    def __init__(self, providers: Sequence[str], cwd: str):
        """``providers`` are the root module's Terraform provider types; each
        one's prompts (``<provider>/guidelines/*``, ``<provider>/resources/*``)
        are used when Langfuse has them. A provider without prompts, or a
        module with none yet, gets the general prompts only."""
        self._providers = tuple(providers)
        self._cwd = cwd

    @override
    async def render_target_generator(
        self,
        mode: TargetGenerationMode,
        resources: list[str] | None = None,
    ) -> str:
        t = self._get_template(self._core + f"target_{mode.value}_generator.jinja")
        context: dict[str, Any] = {}
        if mode is TargetGenerationMode.DRIFT:
            policies = await remote_fetcher.fetch(
                prompt_name="targeting_policies",
                scope="general",
                type="guidelines",
                tag=system_config.environment,
            )
            context.update(
                {
                    "RELEVANT_TEMPLATES": resources or [],
                    "TARGETING_POLICIES": policies,
                    "CWD": self._cwd,
                }
            )
        return t.render(**context)

    @override
    async def render_report_generator(self, report_type: ReportType) -> str:
        t = self._get_template(self._core + "report_generator.jinja")
        context: dict[str, Any] = {"REPORT_TYPE": report_type.value}
        if report_type is ReportType.GENERATE:
            context["IMPACT_ANALYSIS_RULES"] = await remote_fetcher.fetch(
                prompt_name="impact",
                scope="general",
                type="compliance",
                tag=system_config.environment,
            )
        return t.render(**context)

    @override
    def render_pr_generator(self, operation_type: OperationType) -> str:
        t = self._get_template(self._core + "pr_generator.jinja")
        # Models miscount characters by 10-20%: aim the prompt below the
        # hard limit PullRequestService enforces, so cuts stay rare.
        limit = system_config.git.pr_description_max_length
        return t.render(
            OPERATION_TYPE=operation_type.value,
            DESCRIPTION_TARGET_LENGTH=limit * 85 // 100,
            TITLE_MAX_LENGTH=min(72, system_config.git.pr_title_max_length),
        )

    @override
    async def render_requests_filter(
        self,
        operation_type: OperationType,
    ) -> str:
        requests_guidelines: str = await remote_fetcher.fetch(
            prompt_name="requests",
            scope="general",
            type="guidelines",
            tag=system_config.environment,
        )
        t = self._get_template(self._core + "requests_filter.jinja")
        return t.render(
            CWD=self._cwd,
            REQUESTS_GUIDELINES=requests_guidelines,
            OPERATION_TYPE=operation_type.value,
        )

    @override
    def render_task_splitter(self, operation_type: OperationType) -> str:
        t = self._get_template(self._core + "task_splitter.jinja")
        return t.render(IS_DRIFT=operation_type is OperationType.DRIFT)

    @override
    def render_filter_reconciliation(self) -> str:
        t = self._get_template(self._core + "filter_reconciliation.jinja")
        return t.render(CWD=self._cwd)

    @override
    def render_import_addresses(self, selected_ids: list[str]) -> str:
        t = self._get_template(self._core + "import_addresses.jinja")
        return t.render(CWD=self._cwd, selected_ids=selected_ids)

    @override
    async def render_filter_drift_exceptions(self) -> str:
        exceptions = await self._fetch_guidelines("drift_exceptions")
        t = self._get_template(self._core + "filter_drift_exceptions.jinja")
        return t.render(DRIFT_EXCEPTIONS=exceptions)

    @override
    def render_joker(self) -> str:
        t = self._get_template(self._message + "joker.jinja")
        return t.render()

    @override
    def render_status_update(self) -> str:
        t = self._get_template(self._message + "status_update.jinja")
        return t.render()

    @override
    def render_chat_reply(self) -> str:
        t = self._get_template(self._message + "chat_reply.jinja")
        return t.render()

    @override
    def render_search_summarizer(self, irrelevant_marker: str) -> str:
        t = self._get_template(self._message + "search_summarizer.jinja")
        return t.render(IRRELEVANT_MARKER=irrelevant_marker)

    @override
    def render_search_selector(self) -> str:
        t = self._get_template(self._message + "search_selector.jinja")
        return t.render()

    @override
    async def render_import_filter(
        self,
        unmanaged_ids: list[str],
        resources: list[str],
        abbreviations: list[str],
    ) -> str:
        concrete_implementations: list[str] = (
            [f"This is the convention for resource naming: {abbreviations}"]
            if abbreviations
            else []
        )
        resources_content = await self._get_resources_templates(resources)
        if resources_content:
            concrete_implementations.extend(
                f"{resource}:\n{content}"
                for resource, content in resources_content.items()
            )
        t = self._get_template(self._core + "import_filter.jinja")
        return t.render(
            UNMANAGED_IDS=unmanaged_ids,
            CONCRETE_IMPLEMENTATION="\n".join(concrete_implementations)
            if concrete_implementations
            else None,
        )

    @override
    async def render_import_exceptions(self) -> str:
        return await self._fetch_guidelines("import_exceptions")

    @override
    async def render_iac_generator(
        self,
        operation_type: OperationType,
        resources: list[str],
        abbreviations: list[str],
    ) -> str:
        context = await self._compose_conventions_context(resources, abbreviations)
        base_template = self._get_template(self._core + "iac_generator.jinja")
        return base_template.render(
            **context,
            IS_IMPORT=operation_type is OperationType.IMPORT,
        )

    @override
    async def render_prompt_compositor(
        self,
        already_selected_templates: list[str] | None = None,
        already_selected_abbreviations: list[str] | None = None,
    ) -> str:
        abbr = await self._fetch_guidelines("abbreviations")
        resources = await self._resource_catalog()

        templates: dict[str, str] | None = await self._get_resources_templates(
            already_selected_templates
        )

        t = self._get_template(self._core + "prompt_compositor.jinja")
        return t.render(
            AVAILABLE_TEMPLATES_LIST=resources,
            AVAILABLE_ABBREVIATIONS_LIST=abbr,
            ALREADY_SELECTED_TEMPLATES=templates,
            ALREADY_SELECTED_ABBREVIATIONS=already_selected_abbreviations,
        )

    @override
    async def render_intent_checker(self, resources: list[str]) -> str:
        """``resources`` are the round's selected resource templates; their
        prompts count as part of the user's request, so the changes they
        ask for are not reported as out of scope."""
        rules = await remote_fetcher.fetch(
            prompt_name="rules",
            scope="general",
            type="intent",
            tag=system_config.environment,
        )
        resources_content = await self._get_resources_templates(resources)
        t = self._get_template(self._core + "intent_checker.jinja")
        return t.render(
            INTENT_RULES=rules,
            RESOURCE_PROMPTS="\n".join(
                f"{r}:\n{c}" for r, c in resources_content.items()
            )
            if resources_content
            else None,
        )

    async def _compose_conventions_context(
        self,
        resources: list[str],
        abbreviations: list[str],
    ) -> dict[str, str | None]:
        concrete_implementations: list[str] = (
            [f"This is the convention for resource naming: {abbreviations}"]
            if abbreviations
            else [""]
        )
        terraform_guidelines: str = await remote_fetcher.fetch(
            prompt_name="terraform",
            scope="general",
            type="guidelines",
            tag=system_config.environment,
        )
        resource_creation = await self._fetch_guidelines("resource_creation")
        networking = await self._fetch_guidelines("networking")
        permissions = await self._fetch_guidelines("permissions")
        resources_content: dict[str, str] | None = await self._get_resources_templates(
            resources
        )
        if resources_content:
            for r, c in resources_content.items():
                concrete_implementations.append(f"{r}:\n{c}")

        return {
            "GENERAL_TERRAFORM_GUIDELINES": terraform_guidelines,
            "RESOURCE_CREATION": resource_creation,
            "NETWORKING": networking,
            "PERMISSIONS": permissions,
            "CONCRETE_IMPLEMENTATION": "\n".join(concrete_implementations),
            "CWD": self._cwd,
        }

    async def _fetch_guidelines(self, name: str) -> str:
        """The ``name`` guidelines of every provider that has them, one section each."""
        sections: list[str] = []
        for provider in self._providers:
            content = await self._fetch_optional(provider, "guidelines", name)
            if content is not None:
                sections.append(
                    content
                    if len(self._providers) == 1
                    else f"## {provider}\n{content}"
                )
        return "\n\n".join(sections)

    async def _resource_catalog(self) -> str:
        """The resource templates of every provider that has some, one
        ``- `name` — description`` line each, a section per provider.

        Built from the ``<provider>/resources/*`` prompts labelled with the
        environment and the description in their config, so a template is
        listed as soon as it exists in Langfuse."""
        sections: list[str] = []
        for provider in self._providers:
            descriptions = await remote_fetcher.descriptions(
                scope=provider,
                type="resources",
                tag=system_config.environment,
            )
            if not descriptions:
                continue
            lines: list[str] = []
            for name, description in descriptions.items():
                if description is None:
                    logging.warning(
                        f"Resource template {provider}/resources/{name} has no "
                        + "description in its config; listed by name only"
                    )
                    lines.append(f"- `{name}`")
                else:
                    lines.append(f"- `{name}` — {description}")
            body = "\n".join(lines)
            sections.append(
                body if len(self._providers) == 1 else f"## {provider}\n{body}"
            )
        return "\n\n".join(sections)

    async def _fetch_optional(
        self,
        provider: str,
        type: Literal["resources", "guidelines"],
        name: str,
    ) -> str | None:
        """A provider prompt, or None when Langfuse has no such prompt."""
        try:
            return await remote_fetcher.fetch(
                prompt_name=name,
                scope=provider,
                type=type,
                tag=system_config.environment,
            )
        except PromptFetchError as e:
            if e.error_code == 404:
                return None
            raise

    async def _get_resources_templates(
        self, resources: list[str]
    ) -> dict[str, str] | None:
        if not resources:
            return None
        rendered_resources: dict[str, str] = {}
        for r in resources:
            # A resource template belongs to one provider: the first that has it.
            for provider in self._providers:
                content = await self._fetch_optional(provider, "resources", r)
                if content is not None:
                    rendered_resources[r] = content
                    break
            else:
                logging.warning(f"No resource template {r!r} for {self._providers}")

        return rendered_resources or None

    @override
    def render_supervisor(self) -> str:
        raise NotImplementedError()
