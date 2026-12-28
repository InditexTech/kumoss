# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

# pyright: basic, reportAssignmentType=false, reportAttributeAccessIssue=false
import unittest

from unittest.mock import patch, AsyncMock
from src.infrastructure.templates.template_adapter import TemplateAdapter
from src.infrastructure.templates._fetcher import remote_fetcher
from src.infrastructure.exceptions import PromptFetchError

from src.shared.config import system_config
from src.shared.constants import (
    OperationType,
    ReportType,
    TargetGenerationMode,
)


PROVIDER_TEST_CASES = {
    "aws": {
        "mock_responses": {
            "abbreviations": "mocked_abbreviations",
            "s3_bucket": "mocked_s3_bucket_content",
        },
        "selected_templates": ["s3_bucket"],
        "selected_abbreviations": ["s3-"],
        "expected_present": [
            "mocked_abbreviations",
            "mocked_s3_bucket",
            "mocked_s3_bucket_content",
        ],
        "expected_absent": ["mocked_lambda_content"],
    },
    "azurerm": {
        "mock_responses": {
            "abbreviations": "mocked_abbreviations",
            "storage_account": "mocked_storage_account_content",
        },
        "selected_templates": ["storage_account"],
        "selected_abbreviations": ["sta-"],
        "expected_present": [
            "mocked_abbreviations",
            "mocked_storage_account",
            "mocked_storage_account_content",
        ],
        "expected_absent": ["mocked_app_service_content"],
    },
    "google": {
        "mock_responses": {
            "abbreviations": "mocked_abbreviations",
            "storage_bucket": "mocked_storage_bucket_content",
        },
        "selected_templates": ["storage_bucket"],
        "selected_abbreviations": ["stb-"],
        "expected_present": [
            "mocked_abbreviations",
            "mocked_storage_bucket",
            "mocked_storage_bucket_content",
        ],
        "expected_absent": ["mocked_cloud_run_content"],
    },
    "oci": {
        "mock_responses": {
            "abbreviations": "mocked_abbreviations",
            "object_storage": "mocked_object_storage_content",
        },
        "selected_templates": ["object_storage"],
        "selected_abbreviations": ["bkt-"],
        "expected_present": [
            "mocked_abbreviations",
            "mocked_object_storage",
            "mocked_object_storage_content",
        ],
        "expected_absent": ["mocked_compute_instance_content"],
    },
    "kubernetes": {
        "mock_responses": {
            "abbreviations": "mocked_abbreviations",
            "deployment": "mocked_deployment_content",
        },
        "selected_templates": ["deployment"],
        "selected_abbreviations": ["deploy-"],
        "expected_present": [
            "mocked_abbreviations",
            "mocked_deployment",
            "mocked_deployment_content",
        ],
        "expected_absent": ["mocked_service_content"],
    },
    "vsphere": {
        "mock_responses": {
            "abbreviations": "mocked_abbreviations",
            "virtual_machine": "mocked_virtual_machine_content",
        },
        "selected_templates": ["virtual_machine"],
        "selected_abbreviations": ["vm-"],
        "expected_present": [
            "mocked_abbreviations",
            "mocked_virtual_machine",
            "mocked_virtual_machine_content",
        ],
        "expected_absent": ["mocked_content_library_content"],
    },
}


class TestTemplateAdapter(unittest.IsolatedAsyncioTestCase):
    @patch.object(remote_fetcher, "descriptions", new_callable=AsyncMock)
    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def _run_prompt_compositor_test(
        self, provider: str, mock_fetch: AsyncMock, mock_descriptions: AsyncMock
    ):
        case = PROVIDER_TEST_CASES[provider]
        mock_fetch.side_effect = lambda prompt_name, **_: case["mock_responses"].get(
            prompt_name, f"default_{prompt_name}_mocked_response"
        )
        [template] = case["selected_templates"]
        mock_descriptions.return_value = {template: "mocked_description"}

        adapter = TemplateAdapter(providers=(provider,), cwd="/test/project")
        prompt = await adapter.render_prompt_compositor(
            already_selected_templates=case["selected_templates"],
            already_selected_abbreviations=case["selected_abbreviations"],
        )

        self.assertIsInstance(prompt, str)
        self.assertIn(f"- `{template}` — mocked_description", prompt)
        mock_descriptions.assert_awaited_once_with(
            scope=provider, type="resources", tag=system_config.environment
        )
        for expected in case["expected_present"]:
            self.assertIn(expected, prompt)
        for absent in case["expected_absent"]:
            self.assertNotIn(absent, prompt)

    async def test_render_prompt_compositor_aws(self):
        await self._run_prompt_compositor_test("aws")

    async def test_render_prompt_compositor_azurerm(self):
        await self._run_prompt_compositor_test("azurerm")

    async def test_render_prompt_compositor_google(self):
        await self._run_prompt_compositor_test("google")

    async def test_render_prompt_compositor_oci(self):
        await self._run_prompt_compositor_test("oci")

    async def test_render_prompt_compositor_kubernetes(self):
        await self._run_prompt_compositor_test("kubernetes")

    async def test_render_prompt_compositor_vsphere(self):
        await self._run_prompt_compositor_test("vsphere")

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_render_requests_filter_generate(self, mock_fetch: AsyncMock):
        mock_fetch.side_effect = lambda prompt_name, **_: (
            f"mocked_{prompt_name}_response"
        )

        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")
        prompt = await adapter.render_requests_filter(
            operation_type=OperationType.GENERATE,
        )

        self.assertIsInstance(prompt, str)
        self.assertIn("mocked_requests_response", prompt)
        self.assertNotIn("prohibited_actions", prompt)
        self.assertIn("/test/project", prompt)
        self.assertIn("Missing parameters NEVER block a creation request", prompt)
        self.assertIn("When in doubt about parameters, accept", prompt)
        self.assertNotIn("DRIFT REQUEST", prompt)
        self.assertIn("requests_filter", prompt)
        self.assertEqual(mock_fetch.await_count, 1)
        self.assertNotIn("{{", prompt)

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_render_requests_filter_drift(self, mock_fetch: AsyncMock):
        mock_fetch.side_effect = lambda prompt_name, **_: (
            f"mocked_{prompt_name}_response"
        )

        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")
        prompt = await adapter.render_requests_filter(
            operation_type=OperationType.DRIFT,
        )

        self.assertIsInstance(prompt, str)
        self.assertIn("mocked_requests_response", prompt)
        self.assertIn("requests_filter", prompt)
        self.assertNotIn("prohibited_actions", prompt)
        self.assertIn("/test/project", prompt)
        self.assertIn("DRIFT REQUEST", prompt)
        self.assertIn("resolve the drift", prompt)
        self.assertIn(
            "infrastructure creation is available through the generation operation",
            prompt,
        )
        self.assertNotIn("Missing parameters NEVER block a creation request", prompt)
        self.assertEqual(mock_fetch.await_count, 1)
        self.assertNotIn("{{", prompt)

    PR_GENERATOR_MARKERS = {
        OperationType.GENERATE: "introduces new or modified Terraform infrastructure",
        OperationType.DRIFT: "remediates configuration drift",
        OperationType.IMPORT: "under Terraform management",
    }

    def _run_pr_generator_test(self, operation_type: OperationType):
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")
        prompt = adapter.render_pr_generator(operation_type=operation_type)

        self.assertIsInstance(prompt, str)
        self.assertIn("<operation_type>", prompt)
        self.assertIn(operation_type.value, prompt)
        self.assertIn("generate_pull_request", prompt)
        self.assertIn("## Summary", prompt)
        for op, marker in self.PR_GENERATOR_MARKERS.items():
            if op is operation_type:
                self.assertIn(marker, prompt)
            else:
                self.assertNotIn(marker, prompt)
        self.assertNotIn("{{", prompt)
        self.assertNotIn("OperationType", prompt)

    def test_render_pr_generator_generate(self):
        self._run_pr_generator_test(OperationType.GENERATE)

    def test_render_pr_generator_drift(self):
        self._run_pr_generator_test(OperationType.DRIFT)

    def test_render_pr_generator_import(self):
        self._run_pr_generator_test(OperationType.IMPORT)

    REPORT_GENERATOR_MARKERS = {
        "plan": ("FOR PLAN ANALYSIS REPORTS", "generate_terraform_plan_report"),
        "drift": ("FOR DRIFT REMEDIATION REPORTS", "generate_terraform_drift_report"),
        "apply": ("FOR APPLY REPORTS", "generate_terraform_apply_report"),
        "import": ("FOR IMPORT REPORTS", "generate_terraform_import_report"),
    }

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def _run_report_generator_test(
        self,
        report_type: ReportType,
        branch: str | None,
        mock_fetch: AsyncMock,
    ):
        mock_fetch.return_value = "- mocked impact rule:\n  - mocked nested rule.\n"

        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")
        prompt = await adapter.render_report_generator(report_type=report_type)

        self.assertIsInstance(prompt, str)
        self.assertIn("<report_type>", prompt)
        self.assertIn(report_type.value, prompt)
        for key, markers in self.REPORT_GENERATOR_MARKERS.items():
            for marker in markers:
                if key == branch:
                    self.assertIn(marker, prompt)
                else:
                    self.assertNotIn(marker, prompt)
        self.assertNotIn("{{", prompt)
        self.assertNotIn("ReportType", prompt)
        return prompt, mock_fetch

    async def test_render_report_generator_generate(self):
        prompt, mock_fetch = await self._run_report_generator_test(
            ReportType.GENERATE, "plan"
        )

        self.assertIn(
            "  4. Analyze Potential Impact:\n"
            "  - mocked impact rule:\n"
            "    - mocked nested rule.\n"
            "\n"
            "  5. Generate Human-Friendly Explanations:",
            prompt,
        )
        mock_fetch.assert_awaited_once_with(
            prompt_name="impact",
            scope="general",
            type="compliance",
            tag=system_config.environment,
        )
        # The plan report reasons about a plan it is given, not the branch.
        self.assertNotIn("diff_history", prompt)

    async def test_render_report_generator_import(self):
        prompt, mock_fetch = await self._run_report_generator_test(
            ReportType.IMPORT, "import"
        )
        mock_fetch.assert_not_awaited()
        self.assertIn("excluded_resource_ids", prompt)

    async def test_render_report_generator_drift(self):
        prompt, mock_fetch = await self._run_report_generator_test(
            ReportType.DRIFT, "drift"
        )
        mock_fetch.assert_not_awaited()

        self.assertIn("REQUIRED FIRST STEP", prompt)
        self.assertIn("diff_history", prompt)
        self.assertIn("sole source of truth", prompt)
        self.assertIn("unreconciled_drift", prompt)
        self.assertIn("whitelisted_exceptions", prompt)
        self.assertIn("belongs in `whitelisted_exceptions` alone", prompt)

    async def test_render_report_generator_apply(self):
        prompt, mock_fetch = await self._run_report_generator_test(
            ReportType.APPLY, "apply"
        )
        mock_fetch.assert_not_awaited()

        self.assertNotIn("diff_history", prompt)

    async def test_render_target_generator_session(self):
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")
        prompt = await adapter.render_target_generator(
            mode=TargetGenerationMode.SESSION
        )

        self.assertIsInstance(prompt, str)
        self.assertIn("REQUIRED FIRST STEP", prompt)
        self.assertIn("diff_history", prompt)
        self.assertIn("sole source of truth", prompt)
        self.assertNotIn("Impact Analysis", prompt)
        self.assertNotIn("Drift Remediation", prompt)
        self.assertIn("depends_on", prompt)

    def test_target_generation_modes_are_session_and_drift_only(self):
        self.assertEqual(
            [m.value for m in TargetGenerationMode],
            ["session", "drift"],
        )

    def test_render_task_splitter_drift(self):
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")
        prompt = adapter.render_task_splitter(operation_type=OperationType.DRIFT)

        self.assertIn("JSON drift report", prompt)
        self.assertIn("dictionary_item_added", prompt)
        self.assertIn("The real infrastructure is the source of truth", prompt)
        self.assertIn("Describe the Change Only", prompt)
        self.assertNotIn("fewest possible side effects", prompt)
        self.assertNotIn("Troubleshooting Strategist", prompt)
        self.assertNotIn("Root Cause", prompt)
        self.assertIn("`report_decomposed_task_operations`", prompt)
        self.assertNotIn("{{", prompt)
        self.assertNotIn("{%", prompt)

    def test_render_task_splitter_terraform_errors(self):
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")
        for operation_type in (OperationType.GENERATE, OperationType.IMPORT):
            with self.subTest(operation_type=operation_type):
                prompt = adapter.render_task_splitter(operation_type=operation_type)

                self.assertIn("Troubleshooting Strategist", prompt)
                self.assertIn("Identify Root Causes", prompt)
                self.assertIn("fewest possible side effects", prompt)
                self.assertNotIn("drift report", prompt)
                self.assertNotIn("source of truth", prompt)
                self.assertNotIn("dictionary_item_added", prompt)
                self.assertIn("`report_decomposed_task_operations`", prompt)
                self.assertNotIn("{{", prompt)
                self.assertNotIn("{%", prompt)

    def test_render_filter_reconciliation(self):
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")
        prompt = adapter.render_filter_reconciliation()

        self.assertIsInstance(prompt, str)
        self.assertIn("REQUIRED FIRST STEP", prompt)
        self.assertIn("diff_history", prompt)
        self.assertIn("report_reconciliation_verdicts", prompt)
        self.assertNotIn("report_decomposed_task_operations", prompt)
        self.assertIn("/test/project", prompt)
        self.assertIn("reverts_session_change", prompt)
        self.assertNotIn("{{", prompt)

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_render_filter_drift_exceptions(self, mock_fetch: AsyncMock):
        mock_fetch.return_value = "mocked_drift_exceptions"
        adapter = TemplateAdapter(providers=("aws",), cwd="/test/project")

        prompt = await adapter.render_filter_drift_exceptions()

        mock_fetch.assert_awaited_once_with(
            prompt_name="drift_exceptions",
            scope="aws",
            type="guidelines",
            tag=system_config.environment,
        )
        self.assertIn("mocked_drift_exceptions", prompt)
        self.assertIn("<exception_rules>", prompt)
        self.assertIn("report_decomposed_task_operations", prompt)
        self.assertIn("Trim it", prompt)
        # Text-only agent: no workspace tools, no working directory.
        self.assertNotIn("diff_history", prompt)
        self.assertNotIn("/test/project", prompt)
        self.assertNotIn("{{", prompt)

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_render_import_exceptions_returns_the_scope_list(
        self, mock_fetch: AsyncMock
    ):
        mock_fetch.return_value = "- /subscriptions/s/resourceGroups/rg-a"
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")

        body = await adapter.render_import_exceptions()

        mock_fetch.assert_awaited_once_with(
            prompt_name="import_exceptions",
            scope="azurerm",
            type="guidelines",
            tag=system_config.environment,
        )
        # Returned verbatim: reading the IDs out of it is the caller's job.
        self.assertEqual(body, "- /subscriptions/s/resourceGroups/rg-a")

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_render_import_filter_leaves_exceptions_to_code(
        self, mock_fetch: AsyncMock
    ):
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")

        prompt = await adapter.render_import_filter(
            unmanaged_ids=["res-1"], resources=[], abbreviations=[]
        )

        self.assertIn("- res-1", prompt)
        self.assertNotIn("exception", prompt.lower())
        mock_fetch.assert_not_awaited()

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_render_target_generator_drift(self, mock_fetch: AsyncMock):
        mock_fetch.return_value = "mocked_drift_guidelines"
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")
        prompt = await adapter.render_target_generator(
            mode=TargetGenerationMode.DRIFT,
            resources=["storage_account"],
        )

        self.assertIsInstance(prompt, str)
        self.assertIn("Drift Remediation", prompt)
        self.assertIn("generate_terraform_targets", prompt)
        self.assertIn("storage_account", prompt)
        self.assertIn("mocked_drift_guidelines", prompt)
        self.assertIn("/test/project", prompt)
        self.assertNotIn("{{", prompt)
        mock_fetch.assert_awaited_once()
        self.assertEqual(
            mock_fetch.await_args.kwargs["prompt_name"], "targeting_policies"
        )
        self.assertEqual(mock_fetch.await_args.kwargs["scope"], "general")


def _not_found(name: str) -> PromptFetchError:
    return PromptFetchError(f"prompt {name} not found", 404)


class TestTemplateAdapterProviders(unittest.IsolatedAsyncioTestCase):
    """A root module may use several providers, or ones without prompts."""

    @staticmethod
    def _langfuse(prompts: dict[tuple[str, str], str]):
        """A fetch double serving ``prompts`` by (scope, name); 404 otherwise."""

        async def fetch(prompt_name: str, scope: str, type: str, tag: str) -> str:
            if (scope, prompt_name) in prompts:
                return prompts[(scope, prompt_name)]
            raise _not_found(f"{scope}-{type}-{prompt_name}")

        return fetch

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_guidelines_of_several_providers_are_joined_by_section(
        self, mock_fetch: AsyncMock
    ):
        mock_fetch.side_effect = self._langfuse(
            {
                ("azurerm", "import_exceptions"): "- /subscriptions/s/rg-a",
                ("google", "import_exceptions"): "- projects/p/topics/t",
            }
        )
        adapter = TemplateAdapter(
            providers=("azurerm", "random", "google"), cwd="/test/project"
        )

        body = await adapter.render_import_exceptions()

        # random has no prompts: skipped, without a heading of its own.
        self.assertEqual(
            body,
            "## azurerm\n- /subscriptions/s/rg-a\n\n## google\n- projects/p/topics/t",
        )
        self.assertEqual(
            [c.kwargs["scope"] for c in mock_fetch.await_args_list],
            ["azurerm", "random", "google"],
        )
        for c in mock_fetch.await_args_list:
            self.assertEqual(c.kwargs["type"], "guidelines")
            self.assertEqual(c.kwargs["prompt_name"], "import_exceptions")

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_a_single_provider_gets_no_section_heading(
        self, mock_fetch: AsyncMock
    ):
        mock_fetch.side_effect = self._langfuse(
            {("aws", "drift_exceptions"): "mocked_drift_exceptions"}
        )
        adapter = TemplateAdapter(providers=("aws",), cwd="/test/project")

        prompt = await adapter.render_filter_drift_exceptions()

        self.assertIn("mocked_drift_exceptions", prompt)
        self.assertNotIn("## aws", prompt)

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_providers_without_prompts_leave_only_the_general_ones(
        self, mock_fetch: AsyncMock
    ):
        mock_fetch.side_effect = self._langfuse(
            {("general", "requests"): "mocked_requests_response"}
        )
        for providers in ((), ("random", "null")):
            with self.subTest(providers=providers):
                adapter = TemplateAdapter(providers=providers, cwd="/test/project")
                prompt = await adapter.render_requests_filter(
                    operation_type=OperationType.GENERATE
                )
                self.assertIn("mocked_requests_response", prompt)
                self.assertEqual(await adapter.render_import_exceptions(), "")

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_errors_other_than_not_found_are_raised(self, mock_fetch: AsyncMock):
        mock_fetch.side_effect = PromptFetchError("langfuse is down", 502)
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")

        with self.assertRaises(PromptFetchError) as ctx:
            await adapter.render_import_exceptions()
        self.assertEqual(ctx.exception.error_code, 502)

    @patch.object(remote_fetcher, "descriptions", new_callable=AsyncMock)
    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_resource_template_comes_from_the_first_provider_that_has_it(
        self, mock_fetch: AsyncMock, mock_descriptions: AsyncMock
    ):
        mock_descriptions.side_effect = lambda scope, **_: {
            "google": {"storage_bucket": "A bucket"},
            "kubernetes": {"deployment": "A deployment"},
        }[scope]
        mock_fetch.side_effect = self._langfuse(
            {
                ("google", "abbreviations"): "google_abbreviations",
                ("kubernetes", "abbreviations"): "k8s_abbreviations",
                ("kubernetes", "deployment"): "k8s_deployment_content",
                ("google", "storage_bucket"): "google_storage_bucket_content",
            }
        )
        adapter = TemplateAdapter(
            providers=("google", "kubernetes"), cwd="/test/project"
        )

        prompt = await adapter.render_prompt_compositor(
            already_selected_templates=["deployment", "storage_bucket", "unknown"],
            already_selected_abbreviations=["deploy-"],
        )

        for expected in (
            "## google\ngoogle_abbreviations",
            "## kubernetes\nk8s_abbreviations",
            "## google\n- `storage_bucket` — A bucket",
            "## kubernetes\n- `deployment` — A deployment",
            "k8s_deployment_content",
            "google_storage_bucket_content",
        ):
            self.assertIn(expected, prompt)
        resource_scopes = [
            c.kwargs["scope"]
            for c in mock_fetch.await_args_list
            if c.kwargs["type"] == "resources"
        ]
        # deployment: google 404, kubernetes hit; storage_bucket: google hit
        # (kubernetes never asked); unknown: neither has it.
        self.assertEqual(
            resource_scopes,
            ["google", "kubernetes", "google", "google", "kubernetes"],
        )

    @patch.object(remote_fetcher, "descriptions", new_callable=AsyncMock)
    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_the_template_list_comes_from_the_resource_prompts(
        self, mock_fetch: AsyncMock, mock_descriptions: AsyncMock
    ):
        # random has no resource prompts: no section; a template without a
        # description is still listed, by name.
        mock_descriptions.side_effect = lambda scope, **_: {
            "aws": {"ec2": None, "vpc": "A VPC. Also select `subnet`."},
            "random": {},
        }[scope]
        mock_fetch.side_effect = self._langfuse({})
        adapter = TemplateAdapter(providers=("aws", "random"), cwd="/test/project")

        with self.assertLogs("src.shared.logger._logger", level="WARNING") as logs:
            prompt = await adapter.render_prompt_compositor()

        self.assertIn(
            "<available_templates>\n## aws\n- `ec2`\n"
            + "- `vpc` — A VPC. Also select `subnet`.\n</available_templates>",
            prompt,
        )
        self.assertNotIn("## random", prompt)
        self.assertIn("aws/resources/ec2 has no description", logs.output[0])
        # resources_list is no longer read.
        self.assertNotIn(
            "resources_list",
            [c.kwargs["prompt_name"] for c in mock_fetch.await_args_list],
        )

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_intent_checker_counts_the_selected_resource_prompts_as_requested(
        self, mock_fetch: AsyncMock
    ):
        mock_fetch.side_effect = self._langfuse(
            {
                ("general", "rules"): "intent_rules_content",
                ("general", "terraform"): "terraform_content",
                ("azurerm", "bastion"): "bastion_content",
            }
        )
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")

        prompt = await adapter.render_intent_checker(resources=["bastion", "unknown"])

        self.assertIn("<intent_rules>\nintent_rules_content\n</intent_rules>", prompt)
        self.assertIn("bastion:\nbastion_content\n</resource_prompts>", prompt)
        self.assertIn("`resource_prompts` ask for", prompt)

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_intent_checker_counts_the_conventions_as_requested(
        self, mock_fetch: AsyncMock
    ):
        mock_fetch.side_effect = self._langfuse(
            {
                ("general", "rules"): "intent_rules_content",
                ("general", "terraform"): "terraform_content",
                ("azurerm", "resource_creation"): "resource_creation_content",
                ("azurerm", "networking"): "networking_content",
                ("azurerm", "permissions"): "permissions_content",
            }
        )
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")

        prompt = await adapter.render_intent_checker(resources=[])

        for tag, content in (
            ("general_terraform_guidelines", "terraform_content"),
            ("resource_creation_rules", "resource_creation_content"),
            ("networking_guidelines", "networking_content"),
            ("permissions_guidelines", "permissions_content"),
        ):
            self.assertIn(f"<{tag}>\n{content}\n</{tag}>", prompt)
        self.assertIn("`conventions` ask for", prompt)
        # The checker has no repository access.
        self.assertNotIn("/test/project", prompt)

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_intent_checker_omits_conventions_the_provider_lacks(
        self, mock_fetch: AsyncMock
    ):
        mock_fetch.side_effect = self._langfuse(
            {
                ("general", "rules"): "intent_rules_content",
                ("general", "terraform"): "terraform_content",
            }
        )
        adapter = TemplateAdapter(providers=("random",), cwd="/test/project")

        prompt = await adapter.render_intent_checker(resources=[])

        self.assertIn("terraform_content", prompt)
        self.assertNotIn("<resource_creation_rules>", prompt)
        self.assertNotIn("<networking_guidelines>", prompt)
        self.assertNotIn("<permissions_guidelines>", prompt)

    @patch.object(remote_fetcher, "fetch", new_callable=AsyncMock)
    async def test_intent_checker_without_resources_has_no_resource_prompts(
        self, mock_fetch: AsyncMock
    ):
        mock_fetch.return_value = "intent_rules_content"
        adapter = TemplateAdapter(providers=("azurerm",), cwd="/test/project")

        prompt = await adapter.render_intent_checker(resources=[])

        self.assertIn("intent_rules_content", prompt)
        self.assertNotIn("resource_prompts", prompt)
        self.assertNotIn("resource prompt", prompt)
        self.assertNotIn(
            "resources",
            [c.kwargs["type"] for c in mock_fetch.await_args_list],
        )


if __name__ == "__main__":
    unittest.main()
