# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Scenario discovery, YAML loading, filtering, and fixture path resolution."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

import yaml
from pydantic import ValidationError

from evals.models import ScenarioSpec


class ScenarioLoadError(ValueError):
    """Raised when a scenario YAML file or referenced fixture is invalid."""


def default_evals_dir() -> Path:
    """Absolute path to ``core/evals`` regardless of current working directory."""
    return Path(__file__).resolve().parent


def default_scenarios_dir() -> Path:
    return default_evals_dir() / "scenarios"


def default_fixtures_dir() -> Path:
    return default_evals_dir() / "fixtures"


def resolve_repo_fixture(fixture_name: str, fixtures_dir: Path | None = None) -> Path:
    """Resolve and validate a repository fixture directory."""
    base = (fixtures_dir or default_fixtures_dir()) / "repos"
    candidate = (base / fixture_name).resolve()
    if not candidate.is_relative_to(base.resolve()):
        raise ScenarioLoadError(f"Repository fixture '{fixture_name}' escapes '{base}'")
    if not candidate.is_dir():
        raise ScenarioLoadError(
            f"Repository fixture '{fixture_name}' not found at '{candidate}'"
        )
    return candidate


def resolve_plan_fixture(fixture_name: str, fixtures_dir: Path | None = None) -> Path:
    """Resolve and validate a plan fixture file (text or JSON)."""
    base = (fixtures_dir or default_fixtures_dir()) / "plans"
    candidate = (base / fixture_name).resolve()
    if not candidate.is_relative_to(base.resolve()):
        raise ScenarioLoadError(f"Plan fixture '{fixture_name}' escapes '{base}'")
    if not candidate.is_file():
        raise ScenarioLoadError(
            f"Plan fixture '{fixture_name}' not found at '{candidate}'"
        )
    return candidate


def load_scenario_file(
    path: Path,
    *,
    fixtures_dir: Path | None = None,
    validate_fixtures: bool = True,
) -> ScenarioSpec:
    """Parse and validate one scenario YAML file."""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise ScenarioLoadError(f"Failed to read scenario '{path}': {e}") from e

    if not isinstance(raw, dict):
        raise ScenarioLoadError(
            f"Scenario '{path}' must be a YAML mapping, got {type(raw).__name__}"
        )

    try:
        spec = ScenarioSpec.model_validate(raw)
    except ValidationError as e:
        raise ScenarioLoadError(f"Invalid scenario '{path}': {e}") from e

    spec = spec.model_copy(update={"source_path": path})

    if validate_fixtures:
        _validate_scenario_fixtures(spec, fixtures_dir=fixtures_dir)

    return spec


def _validate_scenario_fixtures(
    spec: ScenarioSpec, *, fixtures_dir: Path | None = None
) -> None:
    if spec.context.repo_fixture:
        _ = resolve_repo_fixture(spec.context.repo_fixture, fixtures_dir=fixtures_dir)
    if spec.context.plan_text_fixture:
        _ = resolve_plan_fixture(
            spec.context.plan_text_fixture, fixtures_dir=fixtures_dir
        )
    if spec.context.plan_json_fixture:
        _ = resolve_plan_fixture(
            spec.context.plan_json_fixture, fixtures_dir=fixtures_dir
        )


def discover_scenarios(
    scenarios_dir: Path | None = None,
    *,
    fixtures_dir: Path | None = None,
    validate_fixtures: bool = True,
    tier: str | None = None,
    targets: Sequence[str] | None = None,
    tags: Sequence[str] | None = None,
    ids: Sequence[str] | None = None,
) -> list[ScenarioSpec]:
    """Discover, validate, deduplicate, and filter scenarios from disk."""
    root = scenarios_dir or default_scenarios_dir()
    if not root.is_dir():
        return []

    yaml_paths = sorted(
        p for p in root.rglob("*") if p.is_file() and p.suffix in {".yaml", ".yml"}
    )

    loaded: list[ScenarioSpec] = []
    seen_ids: dict[str, Path] = {}
    for path in yaml_paths:
        spec = load_scenario_file(
            path,
            fixtures_dir=fixtures_dir,
            validate_fixtures=validate_fixtures,
        )
        if spec.id in seen_ids:
            raise ScenarioLoadError(
                f"Duplicate scenario id '{spec.id}' in '{path}' and '{seen_ids[spec.id]}'"
            )
        seen_ids[spec.id] = path
        loaded.append(spec)

    return filter_scenarios(loaded, tier=tier, targets=targets, tags=tags, ids=ids)


def filter_scenarios(
    scenarios: Iterable[ScenarioSpec],
    *,
    tier: str | None = None,
    targets: Sequence[str] | None = None,
    tags: Sequence[str] | None = None,
    ids: Sequence[str] | None = None,
) -> list[ScenarioSpec]:
    """Filter loaded scenarios by tier, target, tags (all required), and ids."""
    target_set = set(targets) if targets else None
    tag_set = set(tags) if tags else None
    id_set = set(ids) if ids else None

    result: list[ScenarioSpec] = []
    for spec in scenarios:
        if tier and tier != "all" and spec.tier != tier:
            continue
        if target_set is not None and spec.target not in target_set:
            continue
        if tag_set is not None and not tag_set.issubset(set(spec.tags)):
            continue
        if id_set is not None and spec.id not in id_set:
            continue
        result.append(spec)
    return result
