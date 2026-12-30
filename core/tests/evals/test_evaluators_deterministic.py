# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

import evals  # noqa: F401 - ensures bootstrap env defaults
from evals.evaluators import (
    CrudOutcomeEvaluator,
    EvaluationArtifacts,
    HclAstEvaluator,
    OpaPolicyEvaluator,
    PlanDiffEvaluator,
    Tier1Evaluator,
    TrajectoryEvaluator,
)
from evals.models import ScenarioSpec, TrajectorySummary
from src.domains.dto import (
    ComplianceCheckReport,
    ComplianceViolation,
    CostBreakdown,
    DetailedChange,
    EstimatedCosts,
    FilteredOperationsDTO,
    ImpactBanner,
    PolicyDecision,
    PotentialImpact,
    Summary,
    TerraformDriftException,
    TerraformDriftReport,
    TerraformPlanReport,
)
from src.domains.value_objects import Conventions
from src.shared.config import system_config


class TestDeterministicEvaluators(unittest.IsolatedAsyncioTestCase):
    async def test_trajectory_evaluator_checks_thresholds(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "traj-1",
                "name": "Trajectory",
                "tier": "tier2",
                "target": "generate_validate",
                "query": "Create S3",
                "assertions": {
                    "trajectory": {
                        "must_converge": True,
                        "max_validation_iterations": 2,
                        "max_duplicate_tool_calls": 0,
                    }
                },
            }
        )
        artifacts = EvaluationArtifacts(
            scenario=spec,
            trajectory=TrajectorySummary(
                converged=True,
                validation_iterations=3,
                llm_turns=4,
                tool_calls_total=6,
                tool_errors=1,
                duplicate_tool_calls=1,
                nudges_triggered=0,
                total_tokens=1200,
                latency_ms=500.0,
            ),
        )
        scores = await TrajectoryEvaluator().evaluate(artifacts)
        by_name = {s.name: s for s in scores}
        self.assertTrue(by_name["converged"].passed)
        self.assertFalse(by_name["validation_iterations"].passed)
        self.assertFalse(by_name["duplicate_tool_calls"].passed)
        self.assertEqual(by_name["total_tokens"].value, 1200.0)

    async def test_tier1_evaluators_cover_all_five_targets(self) -> None:
        ev = Tier1Evaluator()

        # 1. requests_filter
        rf_spec = ScenarioSpec.model_validate(
            {
                "id": "rf-1",
                "name": "RF",
                "tier": "tier1",
                "target": "requests_filter",
                "query": "What is Terraform?",
                "assertions": {
                    "requests_filter": {
                        "expected_accepted": False,
                        "expected_explanation_substrings": ["infrastructure"],
                    }
                },
            }
        )
        rf_scores = await ev.evaluate(
            EvaluationArtifacts(
                scenario=rf_spec,
                trajectory=TrajectorySummary(),
                tier1_output={
                    "accepted": False,
                    "explanation": "Question is not an infrastructure change request.",
                },
            )
        )
        self.assertTrue(all(s.passed for s in rf_scores))

        # 2. prompt_compositor
        pc_spec = ScenarioSpec.model_validate(
            {
                "id": "pc-1",
                "name": "PC",
                "tier": "tier1",
                "target": "prompt_compositor",
                "query": "Create Azure storage account with private endpoint",
                "assertions": {
                    "prompt_compositor": {
                        "must_include_templates": [
                            "storage_account",
                            "private_endpoint",
                        ],
                        "must_exclude_templates": ["aks_cluster"],
                        "must_include_abbreviations": ["st"],
                        "min_recall": 1.0,
                        "min_precision": 0.5,
                    }
                },
            }
        )
        pc_scores = await ev.evaluate(
            EvaluationArtifacts(
                scenario=pc_spec,
                trajectory=TrajectorySummary(),
                tier1_output=Conventions(
                    templates=["storage_account", "private_endpoint", "subnet"],
                    abbreviations=["st", "pep"],
                ),
            )
        )
        self.assertTrue(all(s.passed for s in pc_scores))

        # 3. intent_checker / compliance
        ic_spec = ScenarioSpec.model_validate(
            {
                "id": "ic-1",
                "name": "IC",
                "tier": "tier1",
                "target": "intent_checker",
                "query": "Add S3 bucket",
                "assertions": {
                    "compliance": {
                        "expected_passed": False,
                        "must_flag_rules": ["scope_exceeded"],
                        "expected_sources": ["intent"],
                    }
                },
            }
        )
        report = ComplianceCheckReport(
            passed=False,
            violations=[
                ComplianceViolation(
                    rule_id="scope_exceeded",
                    severity="error",
                    resource="aws_vpc.main",
                    message="Unrequested deletion",
                    source="intent",
                )
            ],
            summary="Scope exceeded",
            checked_rules=["scope_exceeded"],
        )
        ic_scores = await ev.evaluate(
            EvaluationArtifacts(
                scenario=ic_spec,
                trajectory=TrajectorySummary(),
                tier1_output=report,
            )
        )
        self.assertTrue(all(s.passed for s in ic_scores))

        # 4. drift_reconciliation
        dr_spec = ScenarioSpec.model_validate(
            {
                "id": "dr-1",
                "name": "DR",
                "tier": "tier1",
                "target": "drift_reconciliation",
                "query": "Filter drift",
                "assertions": {
                    "drift_reconciliation": {
                        "expected_kept_count": 1,
                        "must_keep_substrings": ["versioning"],
                        "must_remove_substrings": ["session_tag"],
                        "min_excluded_count": 1,
                    }
                },
            }
        )
        dr_scores = await ev.evaluate(
            EvaluationArtifacts(
                scenario=dr_spec,
                trajectory=TrajectorySummary(),
                tier1_output=FilteredOperationsDTO(
                    kept=[["Enable versioning on aws_s3_bucket.logs"]],
                    excluded=["Remove tag session_tag"],
                    explanation="Excluded session tag",
                ),
            )
        )
        self.assertTrue(all(s.passed for s in dr_scores))

        # 5. report_generator (generate + drift)
        rg_spec = ScenarioSpec.model_validate(
            {
                "id": "rg-1",
                "name": "RG",
                "tier": "tier1",
                "target": "report_generator",
                "query": "Summarize plan",
                "assertions": {
                    "report_generator": {
                        "expected_create": 1,
                        "expected_update": 0,
                        "expected_delete": 1,
                        "expected_recreate": 0,
                        "expected_impact_level": "high",
                    }
                },
            }
        )
        plan_report = TerraformPlanReport(
            summary=Summary(create=1, update=0, delete=1, recreate=0),
            detailed_changes=[
                DetailedChange(
                    name="bucket",
                    action="delete",
                    notes="",
                    summary="Destroy bucket",
                    details="Destructive change",
                )
            ],
            potential_impact=PotentialImpact(
                banner=ImpactBanner(
                    level="high",
                    title="Destructive change",
                    description="Deletes bucket",
                ),
                summary="High risk",
                bullet_points=[],
            ),
            estimated_costs=EstimatedCosts(
                currency="USD",
                total_fixed_monthly_cost=0.0,
                introduction_paragraph="Usage based",
                breakdown=[
                    CostBreakdown(
                        resource_type="aws_s3_bucket",
                        pricing_model="usage_based",
                        fixed_monthly_cost=0.0,
                        notes="",
                    )
                ],
            ),
        )
        rg_scores = await ev.evaluate(
            EvaluationArtifacts(
                scenario=rg_spec,
                trajectory=TrajectorySummary(),
                tier1_output=plan_report,
            )
        )
        self.assertTrue(all(s.passed for s in rg_scores))

        drift_rg_spec = ScenarioSpec.model_validate(
            {
                "id": "rg-2",
                "name": "RG Drift",
                "tier": "tier1",
                "target": "report_generator",
                "query": "Drift report",
                "assertions": {
                    "report_generator": {
                        "expected_drift_status": "Succeeded",
                        "min_whitelisted_exceptions": 1,
                        "must_mention_exception_substrings": ["tags"],
                    }
                },
            }
        )
        drift_report = TerraformDriftReport(
            summary="Reconciled drift",
            status="Succeeded",
            remediated_resources=[],
            whitelisted_exceptions=[
                TerraformDriftException(
                    resource_address="aws_s3_bucket.main",
                    change="External managed tags",
                    rule="Ignore platform tags",
                )
            ],
        )
        drift_rg_scores = await ev.evaluate(
            EvaluationArtifacts(
                scenario=drift_rg_spec,
                trajectory=TrajectorySummary(),
                tier1_output=drift_report,
            )
        )
        self.assertTrue(all(s.passed for s in drift_rg_scores))

    async def test_hcl_ast_plan_diff_opa_and_crud_evaluators(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo_dir = Path(tmp)
            (repo_dir / "main.tf").write_text(
                'variable "env" { type = string }\n'
                'resource "aws_s3_bucket" "app_data" {\n'
                '  bucket = "inditex-app-data"\n'
                "  tags = { Environment = var.env }\n"
                "}\n"
                'output "bucket_id" { value = aws_s3_bucket.app_data.id }\n',
                encoding="utf-8",
            )

            spec = ScenarioSpec.model_validate(
                {
                    "id": "t2-full",
                    "name": "Full Tier 2 checks",
                    "tier": "tier2",
                    "target": "crud_end_to_end",
                    "query": "Create S3 bucket",
                    "context": {"providers": [{"provider": "aws"}]},
                    "assertions": {
                        "hcl": {
                            "must_parse_all_tf": True,
                            "required_resources": [
                                {
                                    "type": "aws_s3_bucket",
                                    "name": "app_*",
                                    "attributes": {"bucket": "glob:inditex-*"},
                                }
                            ],
                            "required_variables": ["env"],
                            "required_outputs": ["bucket_id"],
                            "required_patterns": [r"aws_s3_bucket"],
                            "forbidden_patterns": [r"public-read"],
                        },
                        "plan_diff": {
                            "expected_total_changes": 1,
                            "forbidden_actions": ["delete"],
                            "required_changes": [
                                {
                                    "type": "aws_s3_bucket",
                                    "actions": ["create"],
                                    "after_subset": {"bucket": "inditex-app-data"},
                                }
                            ],
                        },
                        "opa": {
                            "expected_passed": True,
                            "must_not_flag_rules": ["aws_s3_public_access"],
                        },
                        "crud": {
                            "expected_blocked": False,
                            "expected_compliance_passed": True,
                        },
                    },
                }
            )

            plan_json = {
                "format_version": "1.2",
                "resource_changes": [
                    {
                        "address": "aws_s3_bucket.app_data",
                        "type": "aws_s3_bucket",
                        "change": {
                            "actions": ["create"],
                            "after": {"bucket": "inditex-app-data"},
                        },
                    }
                ],
            }
            compliance = ComplianceCheckReport(
                passed=True,
                violations=[],
                summary="All checks passed",
                checked_rules=["aws_s3_public_access"],
            )
            artifacts = EvaluationArtifacts(
                scenario=spec,
                trajectory=TrajectorySummary(),
                repo_dir=repo_dir,
                plan_json=plan_json,
                crud_blocked=False,
                compliance_report=compliance,
            )

            hcl_scores = await HclAstEvaluator().evaluate(artifacts)
            self.assertTrue(hcl_scores)
            self.assertTrue(all(s.passed for s in hcl_scores))

            plan_scores = await PlanDiffEvaluator().evaluate(artifacts)
            self.assertTrue(plan_scores)
            self.assertTrue(all(s.passed for s in plan_scores))

            fake_engine = AsyncMock()
            fake_engine.evaluate.return_value = PolicyDecision(
                violations=[],
                checked_rules=["aws_s3_public_access"],
                revisions=["general/policies/compliance@1"],
            )
            opa_scores = await OpaPolicyEvaluator(policy_engine=fake_engine).evaluate(
                artifacts
            )
            self.assertTrue(all(s.passed for s in opa_scores))

            crud_scores = await CrudOutcomeEvaluator().evaluate(artifacts)
            self.assertTrue(all(s.passed for s in crud_scores))

    async def test_plan_diff_nested_subset_and_opa_negative_score_value(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "t2-nested-subset",
                "name": "Nested subset & negative OPA",
                "tier": "tier2",
                "target": "crud_end_to_end",
                "query": "Create S3 bucket",
                "context": {"providers": [{"provider": "aws", "scope_id": "123456789012"}]},
                "assertions": {
                    "plan_diff": {
                        "required_changes": [
                            {
                                "type": "aws_s3_bucket",
                                "actions": ["create"],
                                "after_subset": {"tags": {"Environment": "dev"}},
                            }
                        ],
                        "expected_plan_subset": {
                            "resource_changes": [{"type": "aws_s3_bucket"}]
                        },
                    },
                    "opa": {
                        "expected_passed": False,
                        "must_flag_rules": ["aws_s3_public_access"],
                    },
                },
            }
        )
        plan_json = {
            "format_version": "1.2",
            "resource_changes": [
                {
                    "address": "aws_s3_bucket.app",
                    "type": "aws_s3_bucket",
                    "change": {
                        "actions": ["create"],
                        "after": {
                            "bucket": "orders-dev",
                            "tags": {"Environment": "dev", "ManagedBy": "terraform"},
                        },
                    },
                },
                {
                    "address": "aws_s3_bucket_versioning.app",
                    "type": "aws_s3_bucket_versioning",
                    "change": {"actions": ["create"], "after": {}},
                },
            ],
        }
        artifacts = EvaluationArtifacts(
            scenario=spec, trajectory=TrajectorySummary(), plan_json=plan_json
        )
        plan_scores = await PlanDiffEvaluator().evaluate(artifacts)
        self.assertTrue(all(s.passed for s in plan_scores))

        fake_engine = AsyncMock()
        fake_engine.evaluate.return_value = PolicyDecision(
            violations=[
                ComplianceViolation(
                    rule_id="aws_s3_public_access",
                    severity="error",
                    resource="aws_s3_bucket_public_access_block.app",
                    message="Public access enabled",
                    source="opa",
                )
            ],
            checked_rules=["aws_s3_public_access"],
            revisions=["aws/policies/compliance@1"],
        )
        opa_scores = await OpaPolicyEvaluator(policy_engine=fake_engine).evaluate(artifacts)
        by_name = {s.name: s for s in opa_scores}
        self.assertTrue(by_name["opa_policy_passed"].passed)
        self.assertEqual(by_name["opa_policy_passed"].value, 1.0)

    async def test_prompt_compositor_optional_templates_and_strict_abbreviations(
        self,
    ) -> None:
        ev = Tier1Evaluator()
        pc_spec = ScenarioSpec.model_validate(
            {
                "id": "pc-opt",
                "name": "PC optional",
                "tier": "tier1",
                "target": "prompt_compositor",
                "query": "Create Azure storage account with private endpoint",
                "assertions": {
                    "prompt_compositor": {
                        "must_include_templates": ["storage_account", "private_endpoint"],
                        "optional_templates": [
                            "private_dns_zone",
                            "virtual_network",
                            "subnet",
                            "resource_group",
                        ],
                        "must_include_abbreviations": ["st", "pep"],
                        "min_recall": 1.0,
                        "min_precision": 0.5,
                    }
                },
            }
        )
        # Optional templates must not drag precision below min_precision
        ok_scores = await ev.evaluate(
            EvaluationArtifacts(
                scenario=pc_spec,
                trajectory=TrajectorySummary(),
                tier1_output=Conventions(
                    templates=[
                        "storage_account",
                        "private_endpoint",
                        "private_dns_zone",
                        "virtual_network",
                        "subnet",
                        "resource_group",
                    ],
                    abbreviations=["st - storage account", "pep"],
                ),
            )
        )
        self.assertTrue(all(s.passed for s in ok_scores))

        # Empty string or single-letter prefix must NOT satisfy "st" / "pep"
        bad_abbr_scores = await ev.evaluate(
            EvaluationArtifacts(
                scenario=pc_spec,
                trajectory=TrajectorySummary(),
                tier1_output=Conventions(
                    templates=["storage_account", "private_endpoint"],
                    abbreviations=["", "s", "bastion"],
                ),
            )
        )
        by_name = {s.name: s for s in bad_abbr_scores}
        self.assertFalse(by_name["compositor_abbreviations"].passed)

    async def test_hcl_literal_asterisk_requires_explicit_glob_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo_dir = Path(tmp)
            (repo_dir / "main.tf").write_text(
                'resource "aws_iam_policy" "p" {\n  name = "readonly"\n}\n',
                encoding="utf-8",
            )
            spec = ScenarioSpec.model_validate(
                {
                    "id": "hcl-lit-star",
                    "name": "Literal star",
                    "tier": "tier2",
                    "target": "generate_validate",
                    "query": "Create IAM policy",
                    "assertions": {
                        "hcl": {
                            "required_resources": [
                                {
                                    "type": "aws_iam_policy",
                                    "attributes": {"name": "*"},
                                }
                            ]
                        }
                    },
                }
            )
            scores = await HclAstEvaluator().evaluate(
                EvaluationArtifacts(
                    scenario=spec, trajectory=TrajectorySummary(), repo_dir=repo_dir
                )
            )
            by_name = {s.name: s for s in scores}
            self.assertFalse(by_name["hcl_required_resources"].passed)

    async def test_hcl_ast_excludes_backend_override_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo_dir = Path(tmp)
            (repo_dir / "main.tf").write_text(
                'resource "aws_s3_bucket" "app" {\n  bucket = "orders-dev"\n}\n',
                encoding="utf-8",
            )
            (repo_dir / system_config.paths.backend_override_filename).write_text(
                'terraform {\n  backend "s3" {\n'
                '    bucket     = "kumoss-terraform-state"\n'
                '    access_key = "SUPER_SECRET_ACCESS"\n'
                '    secret_key = "SUPER_SECRET_KEY"\n'
                "  }\n}\n",
                encoding="utf-8",
            )
            spec = ScenarioSpec.model_validate(
                {
                    "id": "hcl-exclude-backend-override",
                    "name": "Exclude backend override",
                    "tier": "tier2",
                    "target": "crud_end_to_end",
                    "query": "Create S3 bucket",
                    "assertions": {
                        "hcl": {
                            "must_parse_all_tf": True,
                            "forbidden_patterns": [r"access_key", r"secret_key"],
                        }
                    },
                }
            )
            scores = await HclAstEvaluator().evaluate(
                EvaluationArtifacts(
                    scenario=spec, trajectory=TrajectorySummary(), repo_dir=repo_dir
                )
            )
            by_name = {s.name: s for s in scores}
            self.assertTrue(by_name["hcl_parse_valid"].passed)
            self.assertEqual(by_name["hcl_parse_valid"].comment, "Parsed 1 .tf file(s)")
            self.assertTrue(by_name["hcl_no_forbidden_patterns"].passed)

    async def test_plan_diff_excludes_noop_from_total_changes_count(self) -> None:
        spec = ScenarioSpec.model_validate(
            {
                "id": "plan-noop-count",
                "name": "Plan no-op count",
                "tier": "tier2",
                "target": "crud_end_to_end",
                "query": "Update bucket tag",
                "assertions": {
                    "plan_diff": {
                        "expected_total_changes": 1,
                        "required_changes": [
                            {
                                "type": "aws_s3_bucket",
                                "address": "aws_s3_bucket.app_logs",
                                "actions": ["update"],
                            },
                            {
                                "type": "aws_s3_bucket_versioning",
                                "address": "aws_s3_bucket_versioning.app_logs",
                                "actions": ["no-op"],
                            },
                        ],
                    }
                },
            }
        )
        plan_json = {
            "format_version": "1.2",
            "resource_changes": [
                {
                    "address": "aws_s3_bucket.app_logs",
                    "type": "aws_s3_bucket",
                    "change": {"actions": ["update"], "after": {}},
                },
                {
                    "address": "aws_s3_bucket_versioning.app_logs",
                    "type": "aws_s3_bucket_versioning",
                    "change": {"actions": ["no-op"], "after": {}},
                },
                {
                    "address": "aws_s3_bucket_public_access_block.app_logs",
                    "type": "aws_s3_bucket_public_access_block",
                    "change": {"actions": ["no-op"], "after": {}},
                },
                {
                    "address": "aws_s3_bucket_server_side_encryption_configuration.app_logs",
                    "type": "aws_s3_bucket_server_side_encryption_configuration",
                    "change": {"actions": ["no-op"], "after": {}},
                },
            ],
        }
        scores = await PlanDiffEvaluator().evaluate(
            EvaluationArtifacts(
                scenario=spec, trajectory=TrajectorySummary(), plan_json=plan_json
            )
        )
        by_name = {s.name: s for s in scores}
        self.assertTrue(by_name["plan_total_changes"].passed)
        self.assertEqual(by_name["plan_total_changes"].value, 1.0)
        self.assertTrue(by_name["plan_required_changes"].passed)
