# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

import asyncio
from collections.abc import Awaitable

import httpx

from src.infrastructure.exceptions import PromptFetchError
from src.infrastructure.templates._langfuse_prompts import (
    LangfusePrompts,
    PromptVersion,
    default_client,
)
from src.infrastructure.templates._seed_loader import PromptType
from src.infrastructure.templates._seed_loader import prompt_name as langfuse_name
from src.shared.constants import Environment


class _PromptFetcher:
    def __init__(self, prompts: LangfusePrompts | None = None):
        self.__prompts = prompts or default_client()

    # Not cached: the version a label points at is read at every call, so
    # moving a label in Langfuse takes effect on the next session.
    async def fetch(
        self,
        prompt_name: str,
        # "general", or a Terraform provider type name (azurerm, google...).
        scope: str,
        type: PromptType,
        tag: Environment,
    ) -> str:
        """The text of the version labelled ``tag``.

        Raises:
            PromptFetchError: 404 when the prompt or the label does not
                exist (callers skip optional prompts on it), the Langfuse
                status for any other refusal, 502 for a prompt that is not
                a single text and 500 when Langfuse could not be reached.
        """
        text, _ = await self.fetch_versioned(prompt_name, scope, type, tag)
        return text

    async def fetch_versioned(
        self,
        prompt_name: str,
        scope: str,
        type: PromptType,
        tag: Environment,
    ) -> tuple[str, str]:
        """The text of the version labelled ``tag`` and that version as
        ``<prompt name>@<version>``. Raises like ``fetch``."""
        qualified_name = langfuse_name(scope, type, prompt_name)
        version = await _reading(
            qualified_name, self.__prompts.get(qualified_name, label=tag)
        )
        if version is None:
            raise PromptFetchError(
                message=f"prompt_name={qualified_name}. No version labelled '{tag}'",
                error_code=404,
            )
        if version.text is None:
            raise PromptFetchError(
                message=(
                    f"prompt_name={qualified_name}. Version {version.version} is "
                    + "not a single text prompt"
                ),
                error_code=502,
            )
        return version.text, f"{version.name}@{version.version}"

    async def descriptions(
        self, scope: str, type: PromptType, tag: Environment
    ) -> dict[str, str | None]:
        """Each ``<scope>/<type>/*`` prompt with a version labelled ``tag``,
        by name, and the ``description`` of that version's config (None
        when it has none), sorted by name.

        Raises:
            PromptFetchError: as ``fetch``, for Langfuse refusing or not
                answering.
        """
        folder = langfuse_name(scope, type, "")
        names = await _reading(f"{folder}*", self.__prompts.names(label=tag))
        names = sorted(n.removeprefix(folder) for n in names if n.startswith(folder))
        versions = await asyncio.gather(
            *(
                _reading(folder + n, self.__prompts.get(folder + n, label=tag))
                for n in names
            )
        )
        return {
            name: _description(version)
            for name, version in zip(names, versions)
            if version is not None
        }


def _description(version: PromptVersion | None) -> str | None:
    """The description in a version's config, when it is a non-empty text."""
    description = version.config.get("description") if version else None
    if isinstance(description, str) and description.strip():
        return description.strip()
    return None


async def _reading[T](qualified_name: str, request: Awaitable[T]) -> T:
    """The answer of a Langfuse read, its failures as PromptFetchError."""
    try:
        return await request
    except httpx.HTTPStatusError as e:
        raise PromptFetchError(
            message=f"prompt_name={qualified_name}. {e}",
            error_code=e.response.status_code,
        ) from e
    except httpx.HTTPError as e:
        raise PromptFetchError(
            message=f"prompt_name={qualified_name}. {e}",
            error_code=500,
        ) from e


# singleton shared by every session
remote_fetcher = _PromptFetcher()
