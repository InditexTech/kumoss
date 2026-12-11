# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""The Cloud to Code layout renderer.

``render_provider`` is the whole scaffold: one ``versions.tf`` per
environment holding a ``terraform { required_providers {} }`` block, written
through hcl2. By default it pins the provider's known-good version; the user
may type any other version and nothing checks it exists.
``inspect_providers`` reads a folder back through the same library, so what
Kumoss writes is what it can read.
"""

import unittest

import hcl2

from src.domains.services.repository_layout_service import (
    DEFAULT_ENVIRONMENT,
    DEFAULT_VERSIONS,
    ENVIRONMENTS,
    VERSIONS_FILE,
    check_bare,
    inspect_providers,
    plan_versions,
    render_provider,
)
from src.shared.exceptions import ExceptionHandler

_AZURERM_DEFAULT = """terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "= 5.16.0"
    }
  }
}
"""

_AWS_DEFAULT = """terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.75.0"
    }
  }
}
"""

_GOOGLE_DEFAULT = """terraform {
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "= 8.12.0"
    }
  }
}
"""


class RenderProviderTest(unittest.TestCase):
    def test_the_file_is_versions_tf(self):
        self.assertEqual(VERSIONS_FILE, "versions.tf")

    def test_defaults_are_pinned_per_provider(self):
        self.assertEqual(render_provider("azurerm"), _AZURERM_DEFAULT)
        self.assertEqual(render_provider("aws"), _AWS_DEFAULT)
        self.assertEqual(render_provider("google"), _GOOGLE_DEFAULT)
        self.assertEqual(
            DEFAULT_VERSIONS, {"azurerm": "5.16.0", "aws": "6.75.0", "google": "8.12.0"}
        )

    def test_a_typed_version_is_written_as_given_and_not_checked(self):
        self.assertEqual(
            render_provider("google", "8.0.1"),
            _GOOGLE_DEFAULT.replace("8.12.0", "8.0.1"),
        )
        self.assertEqual(
            render_provider("aws", "6.0.0"), _AWS_DEFAULT.replace("6.75.0", "6.0.0")
        )

    def test_floating_option_renders_the_major_constraint(self):
        self.assertEqual(
            render_provider("azurerm", "latest", floating=True),
            _AZURERM_DEFAULT.replace("= 5.16.0", "~> 5.0"),
        )
        self.assertEqual(
            render_provider("aws", None, floating=True),
            _AWS_DEFAULT.replace("= 6.75.0", "~> 6.0"),
        )
        self.assertEqual(
            render_provider("google", None, floating=True),
            _GOOGLE_DEFAULT.replace("= 8.12.0", "~> 8.0"),
        )
        # A typed version stays pinned even when floating is allowed.
        self.assertEqual(
            render_provider("google", "8.0.1", floating=True),
            _GOOGLE_DEFAULT.replace("8.12.0", "8.0.1"),
        )

    def test_rejects_bad_providers(self):
        for provider in ("azure", "oci", "kubernetes", "", "AW S"):
            with self.assertRaises(ExceptionHandler):
                render_provider(provider)

    def test_an_exact_version_is_pinned_verbatim(self):
        # The format is checked, the existence is not: an unpublished
        # 9.9.9 is the import's problem, not the scaffolder's.
        content = render_provider("azurerm", "9.9.9")
        self.assertIn('version = "= 9.9.9"', content)

    def test_latest_floats_the_major(self):
        for provider, major in (("azurerm", 5), ("aws", 6), ("google", 8)):
            content = render_provider(provider, "latest")
            self.assertIn(f'version = "~> {major}.0"', content)

    def test_an_omitted_version_pins_the_default(self):
        # `latest` floats; nothing at all is the pinned default.
        self.assertIn('version = "= 5.16.0"', render_provider("azurerm"))
        self.assertIn('version = "= 5.16.0"', render_provider("azurerm", ""))

    def test_a_version_that_is_not_exact_is_refused(self):
        for bad in ("5.16", "~> 5.0", "5.x", "v5.16.0", "5.16.0.1", " latest"):
            with self.assertRaises(ExceptionHandler) as ctx:
                render_provider("azurerm", bad)
            self.assertEqual(ctx.exception.error_code, 422)
            self.assertIn(bad, ctx.exception.message)

    def test_output_is_hcl2_readable_and_declares_one_provider(self):
        for provider in ("azurerm", "aws", "google"):
            content = render_provider(provider)
            parsed = hcl2.loads(content)
            self.assertEqual(len(parsed["terraform"]), 1)
            required = parsed["terraform"][0]["required_providers"][0]
            self.assertEqual(list(required.keys()), [provider, "__is_block__"])

    def test_no_credentials_backend_or_subscription_arguments(self):
        for provider in ("azurerm", "aws", "google"):
            content = render_provider(provider)
            for forbidden in (
                "backend",
                "subscription_id",
                "tenant_id",
                "access_key",
                "secret_key",
                "credentials",
                "project",
            ):
                self.assertNotIn(forbidden, content)


class PlanVersionsTest(unittest.TestCase):
    def test_empty_folder_gets_the_chosen_provider(self):
        planned, current = plan_versions({}, "aws")
        self.assertEqual(planned, {VERSIONS_FILE: _AWS_DEFAULT})
        self.assertEqual(current, [])

    def test_a_typed_version_is_used_when_writing(self):
        planned, current = plan_versions({}, "google", "8.0.1")
        self.assertEqual(
            planned[VERSIONS_FILE], _GOOGLE_DEFAULT.replace("8.12.0", "8.0.1")
        )
        self.assertEqual(current, [])

    def test_floating_is_used_when_writing(self):
        planned, _ = plan_versions({}, "aws", floating=True)
        self.assertEqual(
            planned[VERSIONS_FILE], _AWS_DEFAULT.replace("= 6.75.0", "~> 6.0")
        )

    def test_an_existing_provider_is_returned_and_nothing_is_written(self):
        existing = {VERSIONS_FILE: _AZURERM_DEFAULT, "main.tf": "# base"}
        planned, current = plan_versions(existing, "aws")
        self.assertEqual(planned, existing)
        self.assertEqual(
            current, [{"provider": "azurerm", "version": "5.16.0", "pinned": True}]
        )

    def test_an_existing_provider_is_never_overwritten(self):
        existing = {VERSIONS_FILE: _AZURERM_DEFAULT}
        planned, current = plan_versions(existing, "azurerm", "5.0.0", floating=True)
        self.assertEqual(planned[VERSIONS_FILE], _AZURERM_DEFAULT)
        self.assertEqual(current[0]["version"], "5.16.0")

    def test_every_declared_provider_is_reported_without_duplicates(self):
        existing = {
            VERSIONS_FILE: _AZURERM_DEFAULT + _AWS_DEFAULT,
            "extra.tf": _GOOGLE_DEFAULT,
        }
        planned, current = plan_versions(existing, "google")
        self.assertEqual(planned, existing)
        self.assertEqual(
            [(item["provider"], item["version"]) for item in current],
            [("azurerm", "5.16.0"), ("aws", "6.75.0"), ("google", "8.12.0")],
        )

    def test_a_declaration_in_any_tf_file_counts(self):
        existing = {"main.tf": _AWS_DEFAULT}
        planned, current = plan_versions(existing, "azurerm")
        self.assertEqual(planned, existing)
        self.assertEqual([item["provider"] for item in current], ["aws"])


class EnvironmentsTest(unittest.TestCase):
    def test_fixed_layout_folders(self):
        self.assertEqual(ENVIRONMENTS, ("dev", "pre", "pro"))

    def test_dev_is_the_default_environment(self):
        self.assertEqual(DEFAULT_ENVIRONMENT, "dev")


class InspectProvidersTest(unittest.TestCase):
    def test_empty_folder_declares_nothing(self):
        self.assertEqual(inspect_providers({}), [])

    def test_versions_tf_is_read_back(self):
        found = inspect_providers({VERSIONS_FILE: _AZURERM_DEFAULT})
        self.assertEqual(
            found, [{"provider": "azurerm", "version": "5.16.0", "pinned": True}]
        )

    def test_floating_block_is_reported_unpinned(self):
        content = render_provider("azurerm", floating=True)
        found = inspect_providers({VERSIONS_FILE: content})
        self.assertEqual(
            found, [{"provider": "azurerm", "version": "5.0", "pinned": False}]
        )

    def test_any_tf_file_is_read_in_file_order(self):
        # A provider declared by hand in another file is found the same way.
        found = inspect_providers(
            {
                VERSIONS_FILE: _AZURERM_DEFAULT,
                "extra.tf": _AWS_DEFAULT,
                "main.tf": 'resource "aws_s3_bucket" "b" {}',
            }
        )
        self.assertEqual(
            found,
            [
                {"provider": "azurerm", "version": "5.16.0", "pinned": True},
                {"provider": "aws", "version": "6.75.0", "pinned": True},
            ],
        )

    def test_duplicate_declaration_keeps_the_first(self):
        found = inspect_providers(
            {VERSIONS_FILE: _AZURERM_DEFAULT, "versions-azurerm.tf": _AZURERM_DEFAULT}
        )
        self.assertEqual(len(found), 1)

    def test_block_without_version_is_listed_unpinned(self):
        content = 'terraform {\n  required_providers {\n    google = {\n      source = "hashicorp/google"\n    }\n  }\n}\n'
        found = inspect_providers({"other.tf": content})
        self.assertEqual(
            found, [{"provider": "google", "version": None, "pinned": False}]
        )

    def test_unparseable_file_declares_nothing(self):
        self.assertEqual(inspect_providers({VERSIONS_FILE: "terraform {"}), [])

    def test_inspect_is_the_input_of_plan_versions(self):
        # The wizard's decision: a declared provider is returned as the
        # current value and nothing is written.
        existing = {VERSIONS_FILE: _AZURERM_DEFAULT}
        planned, current = plan_versions(existing, "aws")
        self.assertEqual(planned, existing)
        self.assertEqual([item["provider"] for item in current], ["azurerm"])


class CheckBareTest(unittest.TestCase):
    def test_an_empty_folder_is_bare(self):
        check_bare({})

    def test_the_versions_scaffold_is_bare(self):
        check_bare({VERSIONS_FILE: _AZURERM_DEFAULT})
        check_bare({VERSIONS_FILE: _AWS_DEFAULT})
        check_bare({VERSIONS_FILE: _GOOGLE_DEFAULT})

    def test_a_floating_scaffold_is_bare(self):
        check_bare({VERSIONS_FILE: render_provider("aws", floating=True)})

    def test_comments_and_documentation_files_are_bare(self):
        check_bare({VERSIONS_FILE: "# scaffolded by Kumoss\n" + _AZURERM_DEFAULT})
        check_bare({VERSIONS_FILE: _AZURERM_DEFAULT, "README.md": "# project"})
        check_bare({VERSIONS_FILE: _AZURERM_DEFAULT, ".gitignore": ".terraform"})

    def test_a_second_tf_file_is_refused(self):
        with self.assertRaises(ExceptionHandler) as ctx:
            check_bare({VERSIONS_FILE: _AZURERM_DEFAULT, "main.tf": ""})
        self.assertEqual(ctx.exception.error_code, 409)
        self.assertIn("main.tf", ctx.exception.message)

    def test_a_resource_block_is_refused(self):
        content = _AZURERM_DEFAULT + 'resource "azurerm_resource_group" "rg" {}\n'
        with self.assertRaises(ExceptionHandler) as ctx:
            check_bare({VERSIONS_FILE: content})
        self.assertEqual(ctx.exception.error_code, 409)
        self.assertIn(VERSIONS_FILE, ctx.exception.message)

    def test_an_unparseable_tf_file_is_refused(self):
        with self.assertRaises(ExceptionHandler) as ctx:
            check_bare({VERSIONS_FILE: "terraform {"})
        self.assertEqual(ctx.exception.error_code, 409)

    def test_a_non_scaffold_provider_is_refused(self):
        content = render_provider("azurerm").replace("azurerm", "oci")
        with self.assertRaises(ExceptionHandler) as ctx:
            check_bare({VERSIONS_FILE: content})
        self.assertEqual(ctx.exception.error_code, 409)

    def test_a_non_tf_file_alone_is_bare(self):
        # Nothing to refuse: a README is not Terraform configuration.
        check_bare({"README.md": "# project", ".gitignore": ".terraform"})


if __name__ == "__main__":
    unittest.main()
