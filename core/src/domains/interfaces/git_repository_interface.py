# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from abc import ABC, abstractmethod

from src.domains.dto import RepositoryDTO


class IGitRepositoryProvider(ABC):
    """Create one repository on the deployment's git provider.

    A sibling of ``IGitProvider``: that port drives pull requests on an
    existing repository, this one bootstraps the repository itself.
    """

    @abstractmethod
    async def create_repository(
        self,
        owner: str,
        name: str,
        project: str | None,
        description: str | None,
    ) -> RepositoryDTO | None:
        """Create the repository.

        Args:
            owner: The user or namespace that owns it (the organisation on
                Azure DevOps).
            name: The repository name.
            project: The Azure DevOps project; unused by the other providers.
            description: An optional description.

        Returns:
            The created repository, or ``None`` when one with that name
            already exists: adoption is a decision for the caller, not an
            error here.
        """
