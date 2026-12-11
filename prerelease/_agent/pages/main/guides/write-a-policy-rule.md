# Write a policy rule

Source: https://inditextech.github.io/kumoss/prerelease/main/guides/write-a-policy-rule/

The compliance policies hold your organization’s hard rules for infrastructure changes, such as "no public storage" or "only these regions", and Kumoss checks every generate round’s plan against them: the general policy, `general/policies/compliance`, on every round, and a provider’s policy, `<provider>/policies/compliance`, on the rounds whose root module declares that provider. This guide adds a rule to the Azure policy that stops storage accounts with public network access, tests it, and publishes it. The exact input and decision a policy works with are in [Compliance policy](../reference/compliance-policy.md).

## Prerequisites

- Access to Langfuse prompt management for your deployment; see [Customize prompts](customize-prompts.md).
- Docker, to run the `openpolicyagent/opa:1.22.4-static` image, or OPA 1.22.4 installed locally. 1.22.4 is the version in the core image.
- `orchestration.enable_compliance_checker` set to `true`, the shipped default; see [Configuration](../reference/configuration.md).
- A rough idea of the plan JSON your engine produces with `terraform show -json` or `tofu show -json`.

## How a rule works

Each policy is one Rego module: `package kumoss.compliance` for the general policy, `package kumoss.providers.<provider>` for a provider’s. The general policy’s `critical_deletion` rule shows every part a rule needs:

```rego
package kumoss.compliance

rules contains "critical_deletion" (1)

deny contains finding if { (2)
	some change in input.plan.resource_changes (3)
	change.mode == "managed"
	change.change.actions == ["delete"] (4)
	finding := { (5)
		"rule_id": "critical_deletion",
		"severity": "critical",
		"resource": change.address,
		"message": sprintf(
			"%s is destroyed without being recreated; standalone deletions are never allowed, even when requested.",
			[change.address],
		),
	}
}
```

| **1** | Registers the rule id, so the report lists the rule as passed when it finds nothing. |
| --- | --- |
| **2** | Adds a finding to `deny`, the set of blocking findings, for every case where all the lines in the body hold. `warn` works the same way but does not block. |
| **3** | Loops over the plan’s resource changes. `input.plan` is the plan JSON, unchanged. |
| **4** | The condition: the resource is destroyed and not recreated. |
| **5** | The finding: a rule id, a severity (`error` or `critical`), the resource address, and a message for the user. |

In Rego, the lines of a body are joined by "and": if any line is false or refers to a value that does not exist, the rule produces nothing for that change.

## Steps

1. Create a working folder with this layout: ``` policy-work/ ├── general.rego ├── azurerm.rego └── tests/ └── storage_test.rego ```
2. In Langfuse, open `azurerm/policies/compliance`, and copy the text of the version your environment uses into `azurerm.rego`. Keep the existing rules: the policy is one module, and every new version replaces the whole text. Copy `general/policies/compliance` into `general.rego` the same way; you will not change it, but a round evaluates both together. A rule that concerns one provider’s resources goes in that provider’s policy, which only runs for modules that declare the provider. A rule that spans providers goes in the general policy. For a provider that has no policy yet, create its `<provider>/policies/compliance` prompt with `package kumoss.providers.<provider>`.
3. Add your rule at the end of `azurerm.rego`: ```rego rules contains "azurerm_storage_public_access" deny contains finding if { some change in input.plan.resource_changes change.mode == "managed" change.type == "azurerm_storage_account" change.change.after.public_network_access_enabled == true finding := { "rule_id": "azurerm_storage_public_access", "severity": "error", "resource": change.address, "message": sprintf("%s allows public network access; set public_network_access_enabled = false.", [change.address]), } } ``` Every policy sees the whole plan, so the rule matches on its own resource `type`. A deleted resource has no `after` values, so the rule only matches creates and updates. Prefix the rule id with the provider, as the shipped rules do.
4. (Optional) To report something without blocking, add a rule to `warn` instead of `deny`. This one flags Azure resources without a `cost-center` tag: ```rego rules contains "azurerm_cost_center_tag" warn contains finding if { some change in input.plan.resource_changes change.mode == "managed" startswith(change.type, "azurerm_") some action in change.change.actions action in {"create", "update"} tags := object.get(change.change.after, "tags", {}) not tags["cost-center"] finding := { "rule_id": "azurerm_cost_center_tag", "resource": change.address, "message": sprintf("%s has no cost-center tag.", [change.address]), } } ```
5. Write a test for the rule in `tests/storage_test.rego`: ```rego package kumoss.providers.azurerm_test import data.kumoss.providers.azurerm storage(public) := { "plan": {"resource_changes": [{ "address": "azurerm_storage_account.logs", "mode": "managed", "type": "azurerm_storage_account", "change": { "actions": ["create"], "after": {"public_network_access_enabled": public, "tags": {"cost-center": "analytics"}}, }, }]}, "kumoss": {"schema": "kumoss.compliance.input/v1", "providers": ["azurerm"]}, } test_public_storage_is_denied if { some finding in azurerm.deny with input as storage(true) finding.rule_id == "azurerm_storage_public_access" } test_private_storage_is_allowed if { count(azurerm.deny) == 0 with input as storage(false) } ```
6. From `policy-work/`, run the tests: ```bash docker run --rm -v "$PWD:/w:ro" -w /w \ openpolicyagent/opa:1.22.4-static test -v general.rego azurerm.rego tests ``` Every test reports `PASS` (timings omitted): ``` tests/storage_test.rego:18: data.kumoss.providers.azurerm_test.test_public_storage_is_denied: PASS tests/storage_test.rego:23: data.kumoss.providers.azurerm_test.test_private_storage_is_allowed: PASS -------------------------------------------------------------------------------- PASS: 2/2 ```
7. Check the decision against a real plan from one of your root modules. Wrap its `show -json` in the input document and evaluate it the way the core does: ```bash terraform show -json tfplan > plan.json jq '{plan: ., kumoss: {schema: "kumoss.compliance.input/v1", providers: ["azurerm"]}}' \ plan.json > input.json docker run --rm -i -v "$PWD:/w:ro" -w /w openpolicyagent/opa:1.22.4-static \ eval --stdin-input --strict-builtin-errors --format pretty \ -d general.rego -d azurerm.rego data.kumoss.providers.azurerm < input.json ``` Query `data.kumoss` instead to see the general policy’s decision too, as the core reads it. For a plan that creates a public storage account without a `cost-center` tag, the Azure policy’s decision contains: ```json { "deny": [ { "message": "azurerm_storage_account.logs allows public network access; set public_network_access_enabled = false.", "resource": "azurerm_storage_account.logs", "rule_id": "azurerm_storage_public_access", "severity": "error" } ], "rules": [ "azurerm_cost_center_tag", "azurerm_host_command", "azurerm_public_inbound", "azurerm_storage_public_access", "azurerm_subscription_owner" ], "warn": [ { "message": "azurerm_storage_account.logs has no cost-center tag.", "resource": "azurerm_storage_account.logs", "rule_id": "azurerm_cost_center_tag" } ] } ```
8. Publish the rule: in Langfuse, create a new version of `azurerm/policies/compliance` with the full text of `azurerm.rego`, then move your environment’s label to it. The next generate round uses it. To roll back, move the label to the previous version. See [Change a prompt](customize-prompts.md#change-a-prompt). > **Warning** > One version serves every generate session of the environment > that the policy applies to: every session for the general policy, every > session whose module declares the provider for a provider policy. A > syntax error or a rule that fails at run time does not skip the policy: > it locks each of those rounds with `policy_unavailable` until the label > is on a working version. Move the label only after the tests pass.

## Verify

Send a request that creates a storage account with public network access. The round is locked, and **Why** on the **Deployment Blocked** screen lists `azurerm_storage_public_access` with a **policy** badge; see [If the session is locked](merge-and-apply.md#session-locked).

## Things to keep in mind

- **A rule sees the session’s targets only.** The plan is a `-target` plan, so a rule cannot reason about resources outside the session.
- **Values known only after apply are not in `after`.** They are listed in `after_unknown`; a rule cannot check their final value.
- **Never put attribute values in a message.** The plan JSON carries sensitive values unmasked, and messages end up in the compliance report, the session’s artifacts, and the notification. Name the resource address and the attribute instead.
- **Keep rule ids stable.** They appear in reports, and they are what reviewers and users search for.
- **Do not restate a rule in a prompt.** The guideline and resource prompts feed only the code generator, so a ban written there would be applied a second time, by a model, possibly differently from the policy; see [Change a compliance policy](customize-prompts.md#compliance-policy).
- **Use the policies for conditions on the plan only.** Rules that depend on what the user asked for belong in the intent check; see [Intent check](resolve-a-locked-session.md#intent-check).

## Next steps

- [Compliance policy](../reference/compliance-policy.md) for the full input and decision contract, and every reason a policy can fail to evaluate.
- [Resolve a locked session](resolve-a-locked-session.md) for what users see when your rule denies a plan.
