# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Command-line interface for ``python -m evals``."""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import httpx
import litellm

from evals._bootstrap import PLACEHOLDER_ENV_VARS
from evals.loader import discover_scenarios
from evals.models import RunReport, ScenarioSpec


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals",
        description="Kumoss offline/online LLM Evaluation & Benchmarking Harness",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    _ = sub.add_parser(
        "doctor",
        help="Verify container binaries, /workspaces writability, iac sidecar, Langfuse, and LLM keys.",
    )

    list_p = sub.add_parser("list", help="List discovered evaluation scenarios.")
    _add_filter_args(list_p)

    sync_p = sub.add_parser(
        "sync-datasets",
        help="Idempotently upsert Git YAML scenarios into Langfuse Datasets.",
    )
    _add_filter_args(sync_p)

    run_p = sub.add_parser(
        "run",
        help="Execute selected scenarios, score outcomes, and optionally upload results to Langfuse.",
    )
    _add_filter_args(run_p)
    _ = run_p.add_argument(
        "--prompts",
        default="seed",
        help="Prompt/policy source: 'seed' (default) or 'langfuse:<label>'.",
    )
    _ = run_p.add_argument(
        "--langfuse",
        choices=("auto", "on", "off"),
        default="auto",
        help="Langfuse OTLP + Datasets/Scores export mode (default: auto).",
    )
    _ = run_p.add_argument(
        "--run-name",
        default="",
        help="Experiment run name (auto-generated with timestamp + git SHA if omitted).",
    )
    _ = run_p.add_argument(
        "--main-model",
        default="",
        help="Override main LLM model ID (e.g. anthropic/claude-sonnet-4-6).",
    )
    _ = run_p.add_argument(
        "--small-model",
        default="",
        help="Override small LLM model ID (e.g. anthropic/claude-haiku-4-5).",
    )
    _ = run_p.add_argument(
        "--judge-model",
        default="",
        help="Override LLM-as-Judge model ID (defaults to main model at temperature=0.0).",
    )
    _ = run_p.add_argument(
        "--no-judge",
        action="store_true",
        help="Disable LLM-as-Judge evaluation even when scenarios declare judge_criteria.",
    )
    _ = run_p.add_argument(
        "--terraform-mode",
        choices=("scenario", "offline_hcl", "iac_validate", "iac_plan"),
        default="scenario",
        help="Override Tier 2 ITerraform execution mode (default: per-scenario setting).",
    )
    _ = run_p.add_argument(
        "--full-session-llm",
        action="store_true",
        help="Run production STATUS_UPDATE and CHAT_REPLY filler calls during evals.",
    )
    _ = run_p.add_argument(
        "--offline-tools",
        action="store_true",
        help="Stub external web_search and terraform_docs tools deterministically without network or summarizer calls.",
    )
    _ = run_p.add_argument(
        "--concurrency",
        type=int,
        default=2,
        help="Maximum concurrent scenarios (default: 2).",
    )
    _ = run_p.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional path to write the full JSON RunReport.",
    )
    _ = run_p.add_argument(
        "--keep-workspaces",
        action="store_true",
        help="Keep materialized scenario Git workspaces on disk after completion.",
    )
    return parser


def _add_filter_args(parser: argparse.ArgumentParser) -> None:
    _ = parser.add_argument(
        "--tier",
        choices=("tier1", "tier2", "all"),
        default="all",
        help="Filter by scenario tier (default: all).",
    )
    _ = parser.add_argument(
        "--target",
        action="append",
        default=None,
        help="Filter by target (repeatable, e.g. --target requests_filter).",
    )
    _ = parser.add_argument(
        "--tag",
        action="append",
        default=None,
        help="Filter by tag (repeatable; scenarios must match all tags).",
    )
    _ = parser.add_argument(
        "--id",
        action="append",
        default=None,
        help="Filter by exact scenario id (repeatable).",
    )


async def _cmd_doctor() -> int:
    checks: list[tuple[str, bool, str]] = []

    checks.append(
        (
            "python",
            sys.version_info >= (3, 15),
            f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        )
    )
    for binary in ("git", "rg", "opa"):
        located = shutil.which(binary)
        checks.append((f"binary:{binary}", located is not None, located or "missing"))

    try:
        from src.shared.config import system_config
    except Exception as exc:  # noqa: BLE001 - report config load failures in doctor output
        checks.append(("system_config", False, f"failed to load ({exc})"))
        print("Kumoss Evaluation Harness Doctor")
        print("=" * 72)
        for name, ok, detail in checks:
            status = "OK  " if ok else "WARN"
            print(f"[{status}] {name:<34} {detail}")
        return 0

    from evals.harness.langfuse_client import LangfuseEvalClient

    upload_dir = system_config.paths.upload_folder
    writable = upload_dir.is_dir() and os.access(upload_dir, os.W_OK)
    checks.append(
        (
            f"workspaces:{upload_dir}",
            writable,
            "writable" if writable else "not writable (will fall back to tempdir)",
        )
    )

    iac_endpoint = system_config.services.iac.endpoint.rstrip("/")
    iac_ok, iac_detail = await _probe_http(f"{iac_endpoint}/healthz")
    checks.append(("iac-sidecar:/healthz", iac_ok, iac_detail))

    iac_auth_ok, iac_auth_detail = await _probe_iac_auth(
        iac_endpoint, system_config.services.iac.token
    )
    checks.append(("iac-sidecar:auth", iac_auth_ok, iac_auth_detail))

    async with LangfuseEvalClient.from_system_config() as lf_client:
        lf_ok = await lf_client.health_check()
    checks.append(
        (
            f"langfuse:{system_config.telemetry.langfuse_url}",
            lf_ok,
            "healthy + authenticated" if lf_ok else "unreachable or auth rejected",
        )
    )

    effective_models = {
        str(entry.get("model_name", "")): str(
            cast(dict[str, Any], entry.get("litellm_params") or {}).get("model", "")
        )
        for entry in system_config.llm._effective_model_list()  # pyright: ignore[reportPrivateUsage]
    }
    for label, model_id in (
        ("llm:main", system_config.llm.model),
        ("llm:small", system_config.llm.small_model),
    ):
        resolved_model = effective_models.get(model_id) or model_id
        val = cast(dict[str, Any], litellm.validate_environment(model=resolved_model))
        missing_raw = cast(list[Any], val.get("missing_keys") or [])
        missing: list[str] = [str(k) for k in missing_raw]
        keys_in_env = bool(val.get("keys_in_environment", not missing))
        is_placeholder = (
            resolved_model.startswith("anthropic/")
            and (
                "ANTHROPIC_API_KEY" in PLACEHOLDER_ENV_VARS
                or os.environ.get("ANTHROPIC_API_KEY") == "eval-placeholder-key"
            )
        )
        ok = keys_in_env and not missing and not is_placeholder
        detail = (
            f"{model_id} (missing: {', '.join(missing)})"
            if missing
            else (
                f"{model_id} (placeholder key set — configure real API key for live runs)"
                if is_placeholder
                else (
                    f"{model_id} (credentials present)"
                    if keys_in_env
                    else f"{model_id} (credentials not confirmed)"
                )
            )
        )
        checks.append((label, ok, detail))

    print("Kumoss Evaluation Harness Doctor")
    print("=" * 72)
    for name, ok, detail in checks:
        status = "OK  " if ok else "WARN"
        print(f"[{status}] {name:<34} {detail}")
    return 0


async def _probe_http(
    url: str, *, headers: dict[str, str] | None = None
) -> tuple[bool, str]:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url, headers=headers)
            return resp.status_code < 400, f"HTTP {resp.status_code} ({url})"
    except httpx.HTTPError as exc:
        return False, f"unreachable ({exc})"


async def _probe_iac_auth(iac_endpoint: str, token: str) -> tuple[bool, str]:
    url = f"{iac_endpoint}/v1/jobs/00000000-0000-0000-0000-000000000000"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                url, headers={"Authorization": f"Bearer {token}"}
            )
            if resp.status_code == 404:
                return True, "token accepted (HTTP 404 for probe job)"
            if resp.status_code in (401, 403):
                return False, f"token rejected (HTTP {resp.status_code})"
            return resp.status_code < 400, f"HTTP {resp.status_code} ({url})"
    except httpx.HTTPError as exc:
        return False, f"unreachable ({exc})"


def _cmd_list(args: argparse.Namespace) -> int:
    scenarios = discover_scenarios(
        tier=args.tier,
        targets=args.target,
        tags=args.tag,
        ids=args.id,
    )
    if not scenarios:
        print("No matching scenarios found.")
        return 0
    _print_scenarios_table(scenarios)
    return 0


def _print_scenarios_table(scenarios: Sequence[ScenarioSpec]) -> None:
    header = f"{'ID':<34} {'TIER':<6} {'TARGET':<22} {'TF_MODE':<13} TAGS"
    print(header)
    print("-" * len(header) + "-" * 20)
    for s in scenarios:
        tf_mode = s.context.terraform_mode if s.tier == "tier2" else "-"
        tags = ", ".join(s.tags)
        print(f"{s.id:<34} {s.tier:<6} {s.target:<22} {tf_mode:<13} {tags}")
    print(f"\nTotal: {len(scenarios)} scenario(s)")


async def _cmd_sync_datasets(args: argparse.Namespace) -> int:
    scenarios = discover_scenarios(
        tier=args.tier,
        targets=args.target,
        tags=args.tag,
        ids=args.id,
    )
    if not scenarios:
        print("No matching scenarios to sync.")
        return 0

    from evals.harness.langfuse_client import LangfuseEvalClient
    from evals.runner import sync_scenarios_to_langfuse

    async with LangfuseEvalClient.from_system_config() as client:
        synced = await sync_scenarios_to_langfuse(scenarios, client)

    print("Synced Langfuse Datasets:")
    for dataset_name, info in synced.items():
        print(f"  - {dataset_name} ({info.id}): {info.item_count} item(s)")
    return 0


async def _cmd_run(args: argparse.Namespace) -> int:
    scenarios = discover_scenarios(
        tier=args.tier,
        targets=args.target,
        tags=args.tag,
        ids=args.id,
    )
    if not scenarios:
        print("No matching scenarios found.")
        return 1

    from evals.factory import EvalRunConfig
    from evals.harness.otel_bridge import flush_and_shutdown_telemetry
    from evals.runner import EvalRunner

    config = EvalRunConfig(
        prompt_source=args.prompts,
        main_model=args.main_model,
        small_model=args.small_model,
        judge_model=args.judge_model,
        enable_judge=not args.no_judge,
        terraform_mode_override=args.terraform_mode,
        skip_status_llm=not args.full_session_llm,
        offline_tools=args.offline_tools,
        langfuse_mode=args.langfuse,
        run_name=args.run_name,
        concurrency=args.concurrency,
        keep_workspaces=args.keep_workspaces,
    )

    runner = EvalRunner(config)
    try:
        report = await runner.run(scenarios)
    finally:
        if args.langfuse != "off":
            flush_and_shutdown_telemetry()

    _print_run_report(report)

    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        _ = args.output_json.write_text(
            report.model_dump_json(indent=2), encoding="utf-8"
        )
        print(f"\nWrote JSON report to {args.output_json}")

    return 0 if report.failed == 0 else 1


def _print_run_report(report: RunReport) -> None:
    print(f"\nRun: {report.run_name}")
    print(
        f"Prompts: {report.prompt_source} | Main: {report.main_model} | "
        + f"Small: {report.small_model} | Langfuse: {report.langfuse_enabled}"
    )
    header = (
        f"{'SCENARIO':<34} {'STATUS':<6} {'ITER':>4} {'LLM':>4} "
        + f"{'TOKENS':>8} {'LATENCY':>9}  DETAILS"
    )
    print(header)
    print("-" * 100)
    for res in report.results:
        status = "PASS" if res.passed else "FAIL"
        t = res.trajectory
        failed_scores = [s for s in res.scores if not s.passed]
        if res.error:
            detail = res.error[:80]
        elif failed_scores:
            detail = "; ".join(f"{s.name}: {s.comment}" for s in failed_scores)[:80]
        else:
            detail = f"{len(res.scores)} score(s) ok"
        print(
            f"{res.scenario_id:<34} {status:<6} {t.validation_iterations:>4} "
            + f"{t.llm_turns:>4} {t.total_tokens:>8} {t.latency_ms:>7.0f}ms  {detail}"
        )
    print("-" * 100)
    print(f"Summary: {report.passed}/{report.total} passed, {report.failed} failed")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "doctor":
        return asyncio.run(_cmd_doctor())
    if args.command == "list":
        return _cmd_list(args)
    if args.command == "sync-datasets":
        return asyncio.run(_cmd_sync_datasets(args))
    if args.command == "run":
        return asyncio.run(_cmd_run(args))
    parser.error(f"Unknown command: {args.command}")
