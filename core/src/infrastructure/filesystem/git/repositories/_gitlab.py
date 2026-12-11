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


class GitLabRepositories(IGitRepositoryProvider):
    def __init__(self):
        self.__client: httpx.AsyncClient = httpx.AsyncClient(
            headers={
                "PRIVATE-TOKEN": system_config.git.pat_token,
                "Accept": "application/json",
            },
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
        body: dict[str, object] = {
            "name": name,
            "path": name,
            "namespace_path": owner,
            "visibility": "private",
        }
        if description:
            body["description"] = description
        try:
            response = await self.__client.post(
                url="https://gitlab.com/api/v4/projects",
                content=json.dumps(body),
            )
            _ = response.raise_for_status()
        except httpx.HTTPStatusError as e:
            # GitLab answers a taken path with 400 and the field in
            # `message`; any other 400 is a validation error.
            if e.response.status_code == 400 and "already been taken" in (
                e.response.text
            ):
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
            url=created["web_url"],
            default_branch=created["default_branch"],
        )
