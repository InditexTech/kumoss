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

_API_VERSION = "7.0"


class AzureDevOpsRepositories(IGitRepositoryProvider):
    def __init__(self):
        self.__client: httpx.AsyncClient = httpx.AsyncClient(
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            # ADO accepts any value in the username slot; the PAT goes in the
            # password slot.
            auth=httpx.BasicAuth(
                username="",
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
        if not project:
            raise ExceptionHandler(
                message="Azure DevOps needs a project to create a repository",
                error_code=422,
            )
        try:
            response = await self.__client.post(
                url=(
                    f"https://dev.azure.com/{owner}/{project}/_apis/git/"
                    f"repositories?api-version={_API_VERSION}"
                ),
                content=json.dumps({"name": name, "project": {"name": project}}),
            )
            _ = response.raise_for_status()
        except httpx.HTTPStatusError as e:
            # ADO answers a taken name with 409 TF401179.
            if e.response.status_code == 409 and "TF401179" in e.response.text:
                return None
            raise ExceptionHandler(
                message=e.response.text, error_code=e.response.status_code
            )
        except httpx.TimeoutException:
            raise ExceptionHandler(
                message="repository creation timeout", error_code=504
            )

        created = json.loads(response.content)
        # ADO reports the default branch as a full ref, or `None` on a
        # repository it created without commits; `main` is the branch its
        # own UI creates.
        branch = created.get("defaultBranch") or "refs/heads/main"
        return RepositoryDTO(
            url=created["webUrl"],
            default_branch=branch.removeprefix("refs/heads/"),
        )
