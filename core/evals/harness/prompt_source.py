# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Prompt and policy source switching (``seed`` vs ``langfuse:<label>``).

Both ``TemplateAdapter`` and ``OpaPolicyEngine`` read prompts and Rego
policies through the module singleton
``src.infrastructure.templates._fetcher.remote_fetcher``. Patching its three
methods (``fetch``, ``fetch_versioned``, ``descriptions``) lets the evaluation
harness switch cleanly between local disk seeds (zero Langfuse dependency) and
arbitrary Langfuse experiment labels without modifying ``core/src/``.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import patch

from src.infrastructure.templates._fetcher import (
    _PromptFetcher,  # pyright: ignore[reportPrivateUsage]
    remote_fetcher,
)
from src.infrastructure.templates._langfuse_prompts import (
    LangfusePrompts,
    default_client,
)
from src.infrastructure.templates._seed_loader import PromptType, SeedLoader
from src.infrastructure.templates.prompt_seeder import default_seed_dir

from evals.harness.in_memory_langfuse import (
    DEFAULT_PUBLIC_KEY,
    DEFAULT_SECRET_KEY,
    InMemoryLangfuseTransport,
)

_SEED_LABELS: tuple[str, ...] = ("development", "staging", "production", "seed")


def build_seed_transport(seed_dir: Path | None = None) -> InMemoryLangfuseTransport:
    """Load disk seed files into an in-memory Langfuse prompt transport."""
    loader = SeedLoader(seed_dir or default_seed_dir())
    entries = loader.load()
    transport = InMemoryLangfuseTransport(
        public_key=DEFAULT_PUBLIC_KEY,
        secret_key=DEFAULT_SECRET_KEY,
    )
    for entry in entries:
        _ = transport.add_prompt(
            name=entry.qualified_name,
            body=entry.body,
            labels=_SEED_LABELS,
            config=entry.config,
        )
    return transport


@contextmanager
def prompt_source_override(
    source: str = "seed",
    *,
    seed_dir: Path | None = None,
    langfuse_prompts: LangfusePrompts | None = None,
) -> Generator[None]:
    """Patch ``remote_fetcher`` to serve prompts from ``seed`` or ``langfuse:<label>``.

    Args:
        source: ``"seed"`` to serve directly from disk seed files via an
            in-memory transport, or ``"langfuse:<label>"`` to read from
            Langfuse overriding the requested tag with ``<label>``.
        seed_dir: Optional override for the disk seed directory.
        langfuse_prompts: Optional ``LangfusePrompts`` client (mainly for tests).
    """
    if source == "seed":
        mem = build_seed_transport(seed_dir=seed_dir)
        prompts_client = LangfusePrompts(
            "http://langfuse.invalid/",
            DEFAULT_PUBLIC_KEY,
            DEFAULT_SECRET_KEY,
            transport=mem.as_httpx_transport(),
        )
        delegate = _PromptFetcher(prompts_client)
        with (
            patch.object(remote_fetcher, "fetch", side_effect=delegate.fetch),
            patch.object(
                remote_fetcher,
                "fetch_versioned",
                side_effect=delegate.fetch_versioned,
            ),
            patch.object(
                remote_fetcher,
                "descriptions",
                side_effect=delegate.descriptions,
            ),
        ):
            yield
        return

    if not source.startswith("langfuse:"):
        raise ValueError(
            f"Unsupported prompt source '{source}'; expected 'seed' or 'langfuse:<label>'"
        )
    override_label = source.removeprefix("langfuse:").strip()
    if not override_label:
        raise ValueError("Prompt source 'langfuse:<label>' requires a non-empty label")

    delegate = _PromptFetcher(langfuse_prompts or default_client())

    async def _fetch(
        prompt_name: str,
        scope: str,
        type: PromptType,
        tag: Any,
    ) -> str:
        _ = tag
        return await delegate.fetch(
            prompt_name=prompt_name,
            scope=scope,
            type=type,
            tag=override_label,  # type: ignore[arg-type]
        )

    async def _fetch_versioned(
        prompt_name: str,
        scope: str,
        type: PromptType,
        tag: Any,
    ) -> tuple[str, str]:
        _ = tag
        return await delegate.fetch_versioned(
            prompt_name=prompt_name,
            scope=scope,
            type=type,
            tag=override_label,  # type: ignore[arg-type]
        )

    async def _descriptions(
        scope: str,
        type: PromptType,
        tag: Any,
    ) -> dict[str, str | None]:
        _ = tag
        return await delegate.descriptions(
            scope=scope,
            type=type,
            tag=override_label,  # type: ignore[arg-type]
        )

    with (
        patch.object(remote_fetcher, "fetch", side_effect=_fetch),
        patch.object(remote_fetcher, "fetch_versioned", side_effect=_fetch_versioned),
        patch.object(remote_fetcher, "descriptions", side_effect=_descriptions),
    ):
        yield
