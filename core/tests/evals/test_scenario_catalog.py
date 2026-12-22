# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import json
import unittest

import evals  # noqa: F401 - ensures bootstrap env defaults
import hcl2
from evals.loader import default_fixtures_dir, default_scenarios_dir, discover_scenarios
from lark.exceptions import LarkError

# REUSE-IgnoreStart
_SPDX_MARKER = "SPDX-License-Identifier: Apache-2.0"
# REUSE-IgnoreEnd


class TestScenarioCatalog(unittest.TestCase):
    def test_all_golden_scenarios_load_and_have_expected_coverage(self) -> None:
        scenarios = discover_scenarios(validate_fixtures=True)
        tier1 = [s for s in scenarios if s.tier == "tier1"]
        tier2 = [s for s in scenarios if s.tier == "tier2"]

        self.assertGreaterEqual(len(tier1), 16)
        self.assertGreaterEqual(len(tier2), 7)

        tier1_targets = {s.target for s in tier1}
        self.assertEqual(
            tier1_targets,
            {
                "requests_filter",
                "prompt_compositor",
                "intent_checker",
                "drift_reconciliation",
                "report_generator",
            },
        )
        tier2_targets = {s.target for s in tier2}
        self.assertEqual(tier2_targets, {"generate_validate", "crud_end_to_end"})

        ids = [s.id for s in scenarios]
        self.assertEqual(len(ids), len(set(ids)))

    def test_all_scenario_yaml_files_carry_spdx_header(self) -> None:
        yaml_files = sorted(default_scenarios_dir().rglob("*.yaml"))
        self.assertTrue(yaml_files)
        for path in yaml_files:
            header = path.read_text(encoding="utf-8")[:200]
            self.assertIn(_SPDX_MARKER, header, msg=f"Missing SPDX header in {path}")

    def test_fixture_hcl_and_plan_json_integrity(self) -> None:
        repos_dir = default_fixtures_dir() / "repos"
        for tf_file in sorted(repos_dir.rglob("*.tf")):
            if "aws_broken_hcl" in tf_file.parts and tf_file.name == "main.tf":
                # Intentionally broken fixture for self-repair scenario
                with (
                    self.assertRaises(LarkError),
                    tf_file.open("r", encoding="utf-8") as fh,
                ):
                    _ = hcl2.load(fh)
                continue
            with tf_file.open("r", encoding="utf-8") as fh:
                parsed = hcl2.load(fh)
            self.assertIsInstance(parsed, dict, msg=f"Failed to parse {tf_file}")

        plans_dir = default_fixtures_dir() / "plans"
        json_files = sorted(plans_dir.glob("*.json"))
        self.assertTrue(json_files)
        for plan_file in json_files:
            data = json.loads(plan_file.read_text(encoding="utf-8"))
            self.assertIn(
                "resource_changes", data, msg=f"Invalid plan JSON: {plan_file}"
            )
