# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0
import json
from typing import override

import httpx

from src.domains.dto import RepositoryDTO
from src.domains.interfaces.git_repository_interface import IGitRepositoryProvider
from src.shared.config import system_config
from src.shared.exceptions import ExceptionHandler


class GitHubRepositories(IGitRepositoryProvider):
    def __init__(self):
        self.__client: httpx.AsyncClient = httpx.AsyncClient(
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            auth=httpx.BasicAuth(
                username=system_config.git.pat_user,
                password=system_config.git.pat_token,
            ),
            http2=True,
            http1=True,
            timeout=20,
        )

    @override
    async def create_repository(
        self,
        owner: str,
        name: str,
        project: str | None,
        description: str | None,
    ) -> RepositoryDTO | None:
        body: dict[str, object] = {"name": name, "private": True}
        if description:
            body["description"] = description
        try:
            response = await self.__client.post(
                url=f"https://api.github.com/repos/{owner}/{name}",
                content=json.dumps(body),
            )
            _ = response.raise_for_status()
        except httpx.HTTPStatusError as e:
            # GitHub answers a taken name with 422 and the field in `errors`;
            # any other 422 is a validation error and propagates.
            if e.response.status_code == 422 and "already exists" in e.response.text:
                return None
            raise ExceptionHandler(
                message=e.response.text, error_code=e.response.status_code
            )
        except httpx.TimeoutException:
            raise ExceptionHandler(
                message="repository creation timeout", error_code=504
            )

        created = json.loads(response.content)
        return RepositoryDTO(
            url=created["html_url"],
            default_branch=created["default_branch"],
        )
