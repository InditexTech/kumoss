# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Repository creation through one adapter per git provider.

Each adapter is one HTTP call against its provider's API. A repository
that already exists is an outcome, not a failure (``None``), because the
create call adopts it; anything else the provider refuses propagates with
the provider's status and message.
"""

import json
import unittest
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import httpx

from src.domains.interfaces.git_repository_interface import IGitRepositoryProvider
from src.infrastructure.filesystem.git.repositories import (
    _azure_devops,
    _github,
    _gitlab,
)
from src.infrastructure.filesystem.git.repositories.factory import RepositoryFactory
from src.shared.constants import GitProviderName
from src.shared.exceptions import ExceptionHandler

_GITHUB_CREATED = {
    "html_url": "https://github.com/acme/infra",
    "clone_url": "https://github.com/acme/infra.git",
    "default_branch": "main",
}
_GITLAB_CREATED = {
    "web_url": "https://gitlab.com/acme/infra",
    "http_url_to_repo": "https://gitlab.com/acme/infra.git",
    "default_branch": "main",
}
_ADO_CREATED = {
    "webUrl": "https://dev.azure.com/acme/project/_git/infra",
    "remoteUrl": "https://dev.azure.com/acme/project/_git/infra",
    "defaultBranch": "refs/heads/main",
}


class _AdapterTest(unittest.IsolatedAsyncioTestCase):
    module: Any

    def setUp(self):
        self.requests: list[httpx.Request] = []

    def _client(
        self, answer: httpx.Response
    ) -> Callable[[httpx.Request], httpx.Response]:
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return answer

        return handler

    async def _create(self, handler, **kwargs: Any):
        real = httpx.AsyncClient
        with patch.object(
            self.module.httpx,
            "AsyncClient",
            lambda **kw: real(transport=httpx.MockTransport(handler), **kw),
        ):
            return await self._adapter().create_repository(**kwargs)

    def _adapter(self) -> IGitRepositoryProvider:
        raise NotImplementedError

    def _body(self) -> dict[str, Any]:
        return json.loads(self.requests[0].content)


class GitHubTest(_AdapterTest):
    module = _github

    def _adapter(self):
        return _github.GitHubRepositories()

    async def test_create_posts_to_the_owner_and_parses_the_response(self):
        result = await self._create(
            self._client(httpx.Response(201, json=_GITHUB_CREATED)),
            owner="acme",
            name="infra",
            project=None,
            description="managed by Kumoss",
        )

        self.assertEqual(self.requests[0].method, "POST")
        self.assertEqual(
            str(self.requests[0].url), "https://api.github.com/repos/acme/infra"
        )
        self.assertEqual(
            self._body(),
            {"name": "infra", "private": True, "description": "managed by Kumoss"},
        )
        self.assertEqual(result.url, "https://github.com/acme/infra")
        self.assertEqual(result.default_branch, "main")

    async def test_an_existing_name_is_adopted_not_failed(self):
        result = await self._create(
            self._client(
                httpx.Response(
                    422,
                    json={
                        "message": "Repository creation failed.",
                        "errors": [
                            {
                                "resource": "Repository",
                                "code": "custom",
                                "field": "name",
                                "message": "name already exists on this account",
                            }
                        ],
                    },
                )
            ),
            owner="acme",
            name="infra",
            project=None,
            description=None,
        )
        self.assertIsNone(result)

    async def test_a_forbidden_call_propagates_the_provider_status(self):
        with self.assertRaises(ExceptionHandler) as ctx:
            await self._create(
                self._client(
                    httpx.Response(403, json={"message": "Resource not accessible"})
                ),
                owner="acme",
                name="infra",
                project=None,
                description=None,
            )
        self.assertEqual(ctx.exception.error_code, 403)
        self.assertIn("Resource not accessible", ctx.exception.message)


class GitLabTest(_AdapterTest):
    module = _gitlab

    def _adapter(self):
        return _gitlab.GitLabRepositories()

    async def test_create_posts_to_projects_and_parses_the_response(self):
        result = await self._create(
            self._client(httpx.Response(201, json=_GITLAB_CREATED)),
            owner="acme",
            name="infra",
            project=None,
            description="managed by Kumoss",
        )

        self.assertEqual(
            str(self.requests[0].url), "https://gitlab.com/api/v4/projects"
        )
        self.assertEqual(
            self._body(),
            {
                "name": "infra",
                "path": "infra",
                "namespace_path": "acme",
                "visibility": "private",
                "description": "managed by Kumoss",
            },
        )
        self.assertEqual(result.url, "https://gitlab.com/acme/infra")
        self.assertEqual(result.default_branch, "main")

    async def test_an_existing_path_is_adopted_not_failed(self):
        result = await self._create(
            self._client(
                httpx.Response(
                    400, json={"message": {"path": ["has already been taken"]}}
                )
            ),
            owner="acme",
            name="infra",
            project=None,
            description=None,
        )
        self.assertIsNone(result)

    async def test_a_forbidden_call_propagates_the_provider_status(self):
        with self.assertRaises(ExceptionHandler) as ctx:
            await self._create(
                self._client(httpx.Response(403, json={"message": "403 Forbidden"})),
                owner="acme",
                name="infra",
                project=None,
                description=None,
            )
        self.assertEqual(ctx.exception.error_code, 403)


class AzureDevOpsTest(_AdapterTest):
    module = _azure_devops

    def _adapter(self):
        return _azure_devops.AzureDevOpsRepositories()

    async def test_create_posts_to_the_project_and_parses_the_response(self):
        result = await self._create(
            self._client(httpx.Response(201, json=_ADO_CREATED)),
            owner="acme",
            name="infra",
            project="project",
            description=None,
        )

        self.assertEqual(
            str(self.requests[0].url),
            "https://dev.azure.com/acme/project/_apis/git/repositories?api-version=7.0",
        )
        self.assertEqual(
            self._body(), {"name": "infra", "project": {"name": "project"}}
        )
        self.assertEqual(result.url, "https://dev.azure.com/acme/project/_git/infra")
        self.assertEqual(result.default_branch, "main")

    async def test_an_existing_name_is_adopted_not_failed(self):
        result = await self._create(
            self._client(
                httpx.Response(
                    409,
                    json={
                        "$id": "1",
                        "message": "TF401179: An existing repository ...",
                    },
                )
            ),
            owner="acme",
            name="infra",
            project="project",
            description=None,
        )
        self.assertIsNone(result)

    async def test_a_forbidden_call_propagates_the_provider_status(self):
        with self.assertRaises(ExceptionHandler) as ctx:
            await self._create(
                self._client(httpx.Response(403, json={"message": "denied"})),
                owner="acme",
                name="infra",
                project="project",
                description=None,
            )
        self.assertEqual(ctx.exception.error_code, 403)


class RepositoryFactoryTest(unittest.TestCase):
    def test_each_provider_resolves_to_its_adapter(self):
        self.assertIsInstance(
            RepositoryFactory(GitProviderName.GITHUB).get(),
            _github.GitHubRepositories,
        )
        self.assertIsInstance(
            RepositoryFactory(GitProviderName.GITLAB).get(),
            _gitlab.GitLabRepositories,
        )
        self.assertIsInstance(
            RepositoryFactory(GitProviderName.AZURE_DEVOPS).get(),
            _azure_devops.AzureDevOpsRepositories,
        )

    def test_the_adapter_is_a_singleton(self):
        self.assertIs(
            RepositoryFactory(GitProviderName.GITHUB).get(),
            RepositoryFactory(GitProviderName.GITHUB).get(),
        )

    def test_every_adapter_implements_the_port(self):
        for name in GitProviderName:
            self.assertIsInstance(RepositoryFactory(name).get(), IGitRepositoryProvider)


if __name__ == "__main__":
    unittest.main()
