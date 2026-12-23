# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0

"""Which plan failures count as a data source whose object is gone.

The AWS and Google messages are what ``tofu plan -no-color`` printed with the
real providers. Acting on a wrong answer deletes working code, so most of
these tests are about what must *not* match.
"""

import unittest

from src.shared.utils.plan_errors import missing_data_sources


def _error(message: str, address: str | None, detail: str = "") -> str:
    """One diagnostic, laid out as OpenTofu and Terraform print it."""
    text = f"\nError: {message}\n"
    if address:
        text += (
            f"\n  with {address},\n"
            + "  on main.tf line 5, in data:\n"
            + '   5: data "type" "name" {\n'
        )
    return text + (f"\n{detail}\n" if detail else "")


SECRET = "data.azurerm_key_vault_secret.app_client_id"
SECRET_GONE = _error(
    'KeyVault Secret "app-client-id" (KeyVault URI "https://kv.example/") '
    + "does not exist",
    SECRET,
)


class TestMissingDataSources(unittest.TestCase):
    def test_a_missing_object_is_recognised_per_provider(self):
        cases = {
            SECRET: 'KeyVault Secret "x" (KeyVault URI "https://kv/") does not exist',
            "data.azurerm_storage_account.sta": 'Storage Account (Subscription: "x"\n'
            + 'Resource Group Name: "rg"\nStorage Account Name: "sta") was not found',
            "data.azuread_group.devs": 'No group found with display name: "devs"',
            "data.aws_ssm_parameter.id": "reading SSM Parameter (/app/id): "
            + "couldn't find resource",
            "data.aws_vpc.main": "no matching EC2 VPC found",
            "data.google_secret_manager_secret.id": "projects/demo/secrets/id "
            + "not found",
            "data.google_secret_manager_secret_version.id": "error retrieving "
            + "available secret manager secret versions: googleapi: Error 404: "
            + "Secret [projects/demo/secrets/id] not found or has no versions.\n"
            + "More details:\nReason: notFound, Message: The resource was not found",
        }
        for address, message in cases.items():
            with self.subTest(address=address):
                self.assertEqual(
                    missing_data_sources(_error(message, address)), [address]
                )

    def test_the_name_of_an_object_does_not_change_the_answer(self):
        cases = {
            "data.aws_secretsmanager_secret.db": "reading Secrets Manager Secret "
            + "(db-credentials): couldn't find resource",
            "data.google_secret_manager_secret.db": "projects/demo/secrets/"
            + "db-credentials not found",
            SECRET: 'KeyVault Secret "denied-403" (KeyVault URI "https://kv/") '
            + "does not exist",
            "data.azurerm_servicebus_namespace_authorization_rule.r": "Authorization "
            + 'Rule (Subscription: "x"\nAuthorization Rule Name: "r") was not found',
        }
        for address, message in cases.items():
            with self.subTest(address=address):
                self.assertEqual(
                    missing_data_sources(_error(message, address)), [address]
                )

    def test_any_other_failure_of_a_data_source_is_left_alone(self):
        cases = {
            "aws denied": (
                "data.aws_ssm_parameter.id",
                "reading SSM Parameter (/app/id): operation error SSM: GetParameter, "
                + "https response error StatusCode: 400, AccessDeniedException: User: "
                + "x is not authorized to perform: ssm:GetParameter",
            ),
            "aws throttled": (
                "data.aws_ssm_parameter.id",
                "reading SSM Parameter (/app/id): operation error SSM: GetParameter, "
                + "ThrottlingException: Rate exceeded",
            ),
            "aws unreachable": (
                "data.aws_ssm_parameter.id",
                "reading SSM Parameter (/app/id): request send failed, dial tcp "
                + "127.0.0.1:443: connect: connection refused",
            ),
            "aws ambiguous": (
                "data.aws_vpc.main",
                "multiple EC2 VPCs matched; use additional constraints to reduce "
                + "matches to a single EC2 VPC",
            ),
            # The words "Not Found" are part of a denied request.
            "google denied network": (
                "data.google_compute_network.net",
                "Error when reading or editing Network Not Found : main: googleapi: "
                + "Error 403: Permission 'compute.networks.get' denied on resource "
                + "'projects/demo/global/networks/main' (or it may not exist).",
            ),
            "azure denied": (
                SECRET,
                "retrieving Secret: unexpected status 403 (403 Forbidden) with error: "
                + "Forbidden: The user does not have secrets get permission",
            ),
            "azure login": (
                SECRET,
                "building token: AADSTS700016: Application with identifier 'x' was "
                + "not found in the directory 'y'",
            ),
            "azure quoted status": (
                SECRET,
                'KeyVault Secret "x" does not exist: "403 Forbidden"',
            ),
            "azure dns": (
                SECRET,
                "KeyVault was not found: dial tcp: lookup kv.example: no such host",
            ),
            # OCI gives the same answer to a missing and to a forbidden object.
            "oci": (
                "data.oci_core_vcn.main",
                "404-NotAuthorizedOrNotFound, Authorization failed or requested "
                + "resource not found.",
            ),
            "provider not listed": (
                "data.github_repository.app",
                "GET https://api.github.com/repos/o/app: 404 Not Found []",
            ),
        }
        for name, (address, message) in cases.items():
            with self.subTest(name):
                self.assertEqual(missing_data_sources(_error(message, address)), [])

    def test_a_managed_resource_or_a_provider_never_matches(self):
        for address in (
            "azurerm_key_vault_secret.data",
            "module.data.azurerm_key_vault_secret.x",
            'provider["registry.opentofu.org/hashicorp/azurerm"]',
            None,
        ):
            with self.subTest(address=address):
                self.assertEqual(
                    missing_data_sources(_error("Secret does not exist", address)), []
                )

    def test_one_other_error_leaves_the_whole_failure_alone(self):
        other = _error("Invalid reference", None, detail="Undeclared variable.")

        self.assertEqual(missing_data_sources(SECRET_GONE + other), [])
        self.assertEqual(missing_data_sources(other + SECRET_GONE), [])

    def test_a_warning_does_not_hide_a_missing_object(self):
        warning = "\nWarning: Argument is deprecated\n\n  with azurerm_app.x,\n"

        self.assertEqual(missing_data_sources(warning + SECRET_GONE), [SECRET])

    def test_modules_and_instances_keep_their_full_address(self):
        addresses = [
            'module.app["a.b"].module.kv[0].data.azurerm_key_vault_secret.id["x y"]',
            "data.azurerm_key_vault_secret.id[1]",
        ]
        errors = "".join(_error("Secret does not exist", a) for a in addresses)

        # Terraform reports an address once per failing expression.
        self.assertEqual(missing_data_sources(errors + errors), addresses)

    def test_a_message_wrapped_in_the_detail_is_read_whole(self):
        errors = _error(
            "reading Secret", SECRET, detail="The secret app-client-id does\nnot exist."
        )

        self.assertEqual(missing_data_sources(errors), [SECRET])

    def test_no_errors(self):
        self.assertEqual(missing_data_sources(""), [])
        self.assertEqual(missing_data_sources("terraform plan failed"), [])


if __name__ == "__main__":
    unittest.main()
