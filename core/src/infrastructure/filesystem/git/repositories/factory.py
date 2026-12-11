# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from functools import cache

from src.domains.interfaces.git_repository_interface import IGitRepositoryProvider
from src.infrastructure.filesystem.git.repositories._azure_devops import (
    AzureDevOpsRepositories,
)
from src.infrastructure.filesystem.git.repositories._github import GitHubRepositories
from src.infrastructure.filesystem.git.repositories._gitlab import GitLabRepositories
from src.shared.constants import GitProviderName


# lazily initialize singleton (git-credentials are read at runtime)
@cache
def _github() -> GitHubRepositories:
    return GitHubRepositories()


@cache
def _azure_devops() -> AzureDevOpsRepositories:
    return AzureDevOpsRepositories()


@cache
def _gitlab() -> GitLabRepositories:
    return GitLabRepositories()


class RepositoryFactory:
    def __init__(self, provider: GitProviderName):
        self.__provider = provider

    def get(self) -> IGitRepositoryProvider:
        match self.__provider:
            case GitProviderName.GITHUB:
                return _github()
            case GitProviderName.AZURE_DEVOPS:
                return _azure_devops()
            case GitProviderName.GITLAB:
                return _gitlab()
            case _:
                raise NotImplementedError()
