# Reference

Source: https://inditextech.github.io/kumoss/prerelease/main/reference-overview/

This section is the lookup material for Kumoss, described exhaustively and grouped by what you are looking up. For step-by-step tasks, see [Guides](guides-overview.md).

## Configure

[Configuration](reference/configuration.md)

Every `config.yaml` section and field: type, default, validation rule, and effect.

[Environment variables and secrets](reference/environment-variables.md)

Every variable in `core/env.sample` and the IaC and notifications sidecar `env.sample` files, plus the IaC engine and LLM provider variables.

[LLM providers and models](reference/llm-providers.md)

How Kumoss selects LiteLLM models, provider credential tables, and the `llm.model_list` router escape hatch.

[Terraform providers](reference/terraform-providers.md)

Minimum environment variables per cloud and state backend, plus the exhaustive variable reference.

## CLI

[CLI commands](reference/cli-commands.md)

Every `kumoss` command with its usage, options, and an example, the installer’s variables, and the `config.yaml` keys the CLI owns.

## Behavior

[Operating modes](reference/operating-modes.md)

What each operating mode does today, the inputs every session takes, and how a session runs.

[Compliance policy](reference/compliance-policy.md)

The Rego policy OPA evaluates on every generate round’s plan: input, decision contract, failure semantics, and testing commands.

[Prompt registry](reference/prompt-registry.md)

How prompts are stored, seeded, and fetched in Langfuse, which agent reads which prompt, and the prompts that ship with each provider.

[Root module manifest](reference/root-module-manifest.md)

How Kumoss reads a root module’s providers and inputs, asks for its scopes and variable values once, and keeps them in `kumoss.yaml`.

[Repository layout](reference/repository-layout.md)

How Kumoss finds Terraform roots in a repository: the detection rules and the wizard’s zero/one/many behavior.

[Roles and permissions](reference/roles-and-permissions.md)

The two independent role groups, the complete permission matrix, and who gets which role by default.

## Data and APIs

[Database schema](reference/database-schema.md)

The thirteen tables of core-db, what each records, the enumerated columns, and how rows are deleted.

[HTTP APIs](reference/api/index.md)

Every route the core exposes under `/api/v1`, and the sidecar OpenAPI contracts it consumes as a client: IaC, the SearXNG search engine, notifications, repository mapping, and authorization.

## Limits at a glance

| Limit | Value |
| --- | --- |
| Request and follow-up text | 500 characters |
| Provider scope (subscription, project, account, compartment) | 1024 characters |
| Support message | 500 characters |
| Generate-and-validate attempts per request | 5 in the shipped `config.yaml` (`orchestration.max_validation_iteration`) |
| Drift check inside a generate round | 2 passes |
| Drift remediation session | 3 iterations (`orchestration.max_drift_reports`) |
| One operation per session at a time | A second request while one is running is ignored until it finishes |
| Live progress stream | About 3 hours per connection; reopen the session afterwards |
| [Roles](reference/roles-and-permissions.md) | `developer`: generate, pull request, apply. `devops`: also drift remediation. |
