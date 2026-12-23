# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

import evals  # noqa: F401 - ensures bootstrap env defaults
import yaml
from evals.harness.workspace_builder import WorkspaceFixtureBuilder
from evals.loader import ScenarioLoadError, discover_scenarios, load_scenario_file
from evals.models import ScenarioSpec


class TestScenarioLoader(unittest.TestCase):
    def test_discovers_filters_and_validates_fixtures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scenarios_dir = root / "scenarios"
            fixtures_dir = root / "fixtures"
            (fixtures_dir / "repos" / "aws_min").mkdir(parents=True)
            (fixtures_dir / "repos" / "aws_min" / "main.tf").write_text(
                'terraform { required_version = ">= 1.5" }\n', encoding="utf-8"
            )
            (fixtures_dir / "plans").mkdir(parents=True)
            (fixtures_dir / "plans" / "clean.txt").write_text(
                "Plan: 1 to add, 0 to change, 0 to destroy.\n", encoding="utf-8"
            )

            s1_path = scenarios_dir / "tier1" / "requests_filter" / "s1.yaml"
            s1_path.parent.mkdir(parents=True)
            s1_path.write_text(
                yaml.safe_dump(
                    {
                        "id": "t1-rf-accept",
                        "name": "Accept AWS S3 creation",
                        "tier": "tier1",
                        "target": "requests_filter",
                        "tags": ["aws", "smoke"],
                        "query": "Create an S3 bucket",
                        "context": {
                            "operation": "generate",
                            "providers": [{"provider": "aws"}],
                            "repo_fixture": "aws_min",
                            "plan_text_fixture": "clean.txt",
                        },
                        "assertions": {
                            "requests_filter": {"expected_accepted": True},
                        },
                    }
                ),
                encoding="utf-8",
            )

            s2_path = scenarios_dir / "tier2" / "generate_validate" / "s2.yaml"
            s2_path.parent.mkdir(parents=True)
            s2_path.write_text(
                yaml.safe_dump(
                    {
                        "id": "t2-gv-s3",
                        "name": "Generate S3",
                        "tier": "tier2",
                        "target": "generate_validate",
                        "tags": ["aws", "tier2"],
                        "query": "Create an encrypted S3 bucket",
                        "context": {
                            "operation": "generate",
                            "providers": [{"provider": "aws"}],
                            "repo_fixture": "aws_min",
                            "terraform_mode": "offline_hcl",
                        },
                    }
                ),
                encoding="utf-8",
            )

            all_specs = discover_scenarios(
                scenarios_dir=scenarios_dir, fixtures_dir=fixtures_dir
            )
            self.assertEqual([s.id for s in all_specs], ["t1-rf-accept", "t2-gv-s3"])

            only_t1 = discover_scenarios(
                scenarios_dir=scenarios_dir, fixtures_dir=fixtures_dir, tier="tier1"
            )
            self.assertEqual([s.id for s in only_t1], ["t1-rf-accept"])

            by_tag = discover_scenarios(
                scenarios_dir=scenarios_dir,
                fixtures_dir=fixtures_dir,
                tags=["aws", "smoke"],
            )
            self.assertEqual([s.id for s in by_tag], ["t1-rf-accept"])

            by_id = discover_scenarios(
                scenarios_dir=scenarios_dir,
                fixtures_dir=fixtures_dir,
                ids=["t2-gv-s3"],
            )
            self.assertEqual([s.id for s in by_id], ["t2-gv-s3"])

    def test_rejects_missing_fixture_and_duplicate_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scenarios_dir = root / "scenarios"
            fixtures_dir = root / "fixtures"
            (fixtures_dir / "repos").mkdir(parents=True)
            scenarios_dir.mkdir(parents=True)

            bad = scenarios_dir / "bad.yaml"
            bad.write_text(
                yaml.safe_dump(
                    {
                        "id": "missing-fixture",
                        "name": "Missing",
                        "tier": "tier1",
                        "target": "requests_filter",
                        "query": "hi",
                        "context": {"repo_fixture": "does_not_exist"},
                        "assertions": {
                            "requests_filter": {"expected_accepted": False},
                        },
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ScenarioLoadError):
                load_scenario_file(bad, fixtures_dir=fixtures_dir)

            bad.unlink()
            for fname in ("a.yaml", "b.yaml"):
                (scenarios_dir / fname).write_text(
                    yaml.safe_dump(
                        {
                            "id": "dup-id",
                            "name": fname,
                            "tier": "tier1",
                            "target": "requests_filter",
                            "query": "hi",
                            "assertions": {
                                "requests_filter": {"expected_accepted": False},
                            },
                        }
                    ),
                    encoding="utf-8",
                )
            with self.assertRaises(ScenarioLoadError):
                discover_scenarios(
                    scenarios_dir=scenarios_dir,
                    fixtures_dir=fixtures_dir,
                    validate_fixtures=False,
                )

    def test_rejects_mismatched_tier_and_target(self) -> None:
        with self.assertRaises(ValueError):
            ScenarioSpec.model_validate(
                {
                    "id": "bad-align",
                    "name": "Mismatch",
                    "tier": "tier1",
                    "target": "crud_end_to_end",
                    "query": "Create S3",
                }
            )

    def test_rejects_unknown_yaml_fields_and_missing_tier1_assertion(self) -> None:
        # Unknown typo key under assertions must be rejected (extra="forbid")
        with self.assertRaises(ValueError):
            ScenarioSpec.model_validate(
                {
                    "id": "typo-key",
                    "name": "Typo",
                    "tier": "tier1",
                    "target": "requests_filter",
                    "query": "Create S3",
                    "assertions": {
                        "request_filter": {"expected_accepted": True},
                    },
                }
            )
        # Missing required Tier 1 assertion block must be rejected
        with self.assertRaises(ValueError):
            ScenarioSpec.model_validate(
                {
                    "id": "missing-t1-assertion",
                    "name": "Missing T1",
                    "tier": "tier1",
                    "target": "requests_filter",
                    "query": "Create S3",
                }
            )


class TestWorkspaceFixtureBuilder(unittest.TestCase):
    def test_builds_bare_remote_and_branch_diff_and_cleans_up(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixtures_dir = root / "fixtures"
            repo_src = fixtures_dir / "repos" / "sample"
            repo_src.mkdir(parents=True)
            (repo_src / "main.tf").write_text(
                'resource "null_resource" "a" {}\n', encoding="utf-8"
            )

            spec = ScenarioSpec.model_validate(
                {
                    "id": "ws-test",
                    "name": "Workspace test",
                    "tier": "tier1",
                    "target": "drift_reconciliation",
                    "query": "Check drift",
                    "context": {
                        "repo_fixture": "sample",
                        "branch_files": {
                            "main.tf": 'resource "null_resource" "a" {}\nresource "null_resource" "b" {}\n'
                        },
                    },
                    "assertions": {
                        "drift_reconciliation": {},
                    },
                }
            )

            builder = WorkspaceFixtureBuilder(
                run_id="run-1",
                base_dir=root / "work",
                fixtures_dir=fixtures_dir,
                keep_workspaces=False,
            )
            with builder.build(spec) as ws:
                self.assertTrue(ws.origin_dir.is_dir())
                self.assertTrue(ws.repo_dir.is_dir())
                self.assertEqual(ws.branch_name, "eval/ws-test")

                head_ref = subprocess.run(
                    ["git", "rev-parse", "--abbrev-ref", "origin/HEAD"],
                    cwd=ws.repo_dir,
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout.strip()
                self.assertEqual(head_ref, "origin/main")

                diff_out = subprocess.run(
                    ["git", "diff", "main...HEAD"],
                    cwd=ws.repo_dir,
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
                self.assertIn('resource "null_resource" "b"', diff_out)
                scenario_dir = ws.scenario_dir

            self.assertFalse(scenario_dir.exists())
