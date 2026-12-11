# Glossary

Source: https://inditextech.github.io/kumoss/prerelease/main/glossary/

This glossary lists the terms, abbreviations, and phrases used across the Kumoss documentation, together with their definitions. Use this terminology for clarity and consistency when discussing Kumoss.

## Compliance check

The check of a generated plan after a generate round: the compliance policies, Rego policies evaluated by OPA (a general one and one per provider of the module), then the intent check, an independent, second LLM agent that judges only whether the plan does what the session’s requests ask. Failing findings of either, or a policy that cannot be evaluated — and, optionally, a high-impact verdict — lock the session until a panel editor unlocks it or a later generate round passes clean.

See [How compliance works](architecture/compliance.md) and [Resolve a locked session](guides/resolve-a-locked-session.md).

## Compliance policy

The deterministic part of the compliance check: Rego policies, stored as the Langfuse prompts `general/policies/compliance` and `<provider>/policies/compliance`, that Open Policy Agent evaluates against the plan of every generate round, the general policy always and a provider’s when the root module declares that provider. The same plan always gets the same verdict, and a `deny` finding locks the session.

See [Write a policy rule](guides/write-a-policy-rule.md) and [Compliance policy](reference/compliance-policy.md).

## Drift

Infrastructure changes made outside Terraform — for example a console edit or a hotfix — that no longer match the code. Kumoss can detect drift and generate code that reconciles it.

See [Remediate drift](guides/remediate-drift.md).

## Filter

The phase where a small-model agent classifies a request: a change request proceeds, a question is answered in the conversation, and an out-of-scope or ambiguous request is declined with an explanation.

See [Make a request](guides/make-a-request.md).

## Generation

The phase where the main-model agent edits Terraform files through tools to satisfy the request, committing and pushing the result to the session branch.

See [Follow a session](guides/follow-a-session.md).

## IaC engine

The command-line tool — OpenTofu by default, or HashiCorp Terraform — that the `iac` sidecar runs to initialize, validate, plan, and apply infrastructure code.

See [Deployment view](architecture/deployment-view.md).

## Intent check

The LLM half of the compliance check: an independent agent that reads the session’s requests and the plan and reports only `scope_exceeded` (a change nobody asked for) and `scope_incomplete` (a part of a request left out), with the rules in the `general/intent/rules` prompt. It does not check the organization’s conventions.

See [How compliance works](architecture/compliance.md) and [Resolve a locked session](guides/resolve-a-locked-session.md#intent-check).

## Langfuse

The self-hosted service where Kumoss keeps its prompts and sends its traces. The core reads every prompt from Langfuse at request time, from the version that carries the deployment’s `environment` label.

See [Monitor with Langfuse](guides/monitor-with-langfuse.md) and [Customize prompts](guides/customize-prompts.md).

## Manifest

The `kumoss.yaml` file a session commits in a Terraform root module: the module’s providers, the scope of each provider that has one, the optional var files picked, and the values of its input variables (sensitive ones by name only, their values kept in Kumoss’s object storage). Answered once per root module and reused by every later session on it.

See [Root module manifest](reference/root-module-manifest.md).

## Mode

The operating mode chosen in the web application header: Generate Infrastructure, Partial Drift Remediation, Full Drift Remediation, Partial Import, or Full Import. The drift and import modes require the `devops` operation role.

See [Operating modes](reference/operating-modes.md).

## OpenTofu

The bundled, verified default IaC engine (MPL-2.0). HashiCorp Terraform (BUSL-1.1) is also bundled and selectable with `IAC_BINARY`.

See [Deployment view](architecture/deployment-view.md).

## Operation role

`developer` or `devops`, assigned per user and checked by the API on every IaC route; `devops` is above `developer` and is required for drift remediation.

See [Roles and permissions](reference/roles-and-permissions.md).

## Panel role

An optional, hierarchical role — `viewer`, `editor`, or `admin` — that gates the admin panel: `viewer` reads cross-user sessions, `editor` also toggles a session lock, and `admin` also manages users and roles.

See [Roles and permissions](reference/roles-and-permissions.md).

## Pinned plan

The plan file and validated workspace that a successful generate round renames into the session’s `pinned` directory, replacing any earlier pin, and that `POST /api/v1/iac/apply` executes without re-planning. Only generate rounds pin — drift rounds never do — and apply consumes and discards it whatever the outcome.

See [Merge and apply](guides/merge-and-apply.md).

## Project identifier

What the user named a repository by when it is not its URL, such as `sistemas-kumoss-rsg-esc1-dev`, which the mapping sidecar resolves to the repository. Checked against the repository when a session starts, recorded on the session and in the root module’s manifest, and sent to the IaC sidecar with each command, so an IaC service implementation can pick the credentials the command runs with. Never a credential itself.

See [Root module manifest](reference/root-module-manifest.md#project-identifier).

## Prompt

A text in Langfuse that gives Kumoss’s agents your organization’s standards: conventions, intent rules, impact criteria, exception lists, and the compliance policy. Named `<scope>/<type>/<name>` and seeded from `core/prompts/seed/` on a fresh deployment.

See [Customize prompts](guides/customize-prompts.md) and [Prompt registry](reference/prompt-registry.md).

## Report

Kumoss’s readable summary of the plan: what is created, updated, deleted, or recreated, the potential impact, and an estimated cost.

See [Follow a session](guides/follow-a-session.md).

## Request

The natural-language text a user submits describing the infrastructure change, the drift to reconcile, or the question to ask. Each request within a session opens a round.

See [Make a request](guides/make-a-request.md).

## Round

One request-and-response cycle inside a session, with its own statuses, report, plan, code changes, and pull requests. The first API call creates round 1 with status `started` and the handler immediately opens round 2 for the actual work; the API exposes both a round’s database id and its per-session number, and the web application labels rounds by number.

See [Follow a session](guides/follow-a-session.md).

## Scope

Where a provider’s resources live: the subscription of `azurerm`, the project of `google`, the account of `aws`, or the compartment of `oci`. Kept in the root module’s manifest, sent to the IaC sidecar with each command, and evaluated by the authorization sidecar. Other providers have no scope.

See [Root module manifest](reference/root-module-manifest.md#scopes).

## Session

One conversation with Kumoss about one repository. A session owns a Git branch named `Kumoss/YYYY-MM-DD_HHMMSS` (UTC) and a directory on the shared volume, and each user request within it opens a round.

See [Follow a session](guides/follow-a-session.md).

## Session lock

A flag on the session that blocks apply and pull-request merge. It is set automatically at the end of a generate round when the compliance policy denies the plan (or cannot be evaluated), when the intent check finds an `error` or `critical` violation such as `scope_exceeded`, or, where the deployment enables it, when the impact is High, and cleared either by an admin-panel editor or by a later generate round whose compliance check passes without a high-impact verdict. Some internal material calls this a plan lock.

See [How compliance works](architecture/compliance.md), [Resolve a locked session](guides/resolve-a-locked-session.md), and [Session locks](guides/administer-users-and-locks.md#session-locks).

## Sidecar

An integration point between Kumoss and an organization’s systems, implementing an OpenAPI contract. Kumoss bundles the `iac`, `notifications`, and `mapping` sidecars; for `authz`, provide your own implementation. Any implementation of a contract is used by pointing `services.<name>.endpoint` in `config.yaml` at it.

See [HTTP APIs](reference/api/index.md).

## Validation

The phase where the `iac` sidecar runs `init`, `validate`, and `plan` against the shared workspace to check that the generated code is sound and preview its effect.

See [Follow a session](guides/follow-a-session.md).

## Workspace

The per-run directory, shared with the `iac` sidecar, where Kumoss clones the repository and the IaC engine runs its commands. Each run gets its own directory under the session’s path; only the `pinned` plan is per session.

See [Deployment view](architecture/deployment-view.md).
