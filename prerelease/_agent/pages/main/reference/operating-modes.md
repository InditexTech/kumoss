# Operating modes

Source: https://inditextech.github.io/kumoss/prerelease/main/reference/operating-modes/

Kumoss’s web application offers five operating modes in its header: Generate Infrastructure, Partial Drift Remediation, Full Drift Remediation, Partial Import, and Full Import. This page is the lookup material behind them: the inputs every session provides, the lifecycle every session follows, and a table that compares what each mode does today. The task guides for each mode are [Generate infrastructure](../guides/generate-infrastructure.md), [Remediate drift](../guides/remediate-drift.md), and [Import infrastructure](../guides/import-infrastructure.md).

> **Note**
> The import modes list the scopes of the `azurerm`, `google` and
> `aws` providers only. A root module that uses none of them (only `oci`,
> `kubernetes`, `vsphere`…​) has no scope that can be listed, so an
> import round ends with a report that says so and imports nothing.

## Session inputs

The first request of a session provides the repository URL (`https://` only; it may carry a userinfo username but no password or token), an optional path to the Terraform root inside the repository (see [Repository layout](repository-layout.md#terraform-roots)), the request text and, when the root module needs them, the answers to its inputs. There is no provider question: the session’s providers are the ones the module’s `required_providers` declares, and the scope of each `azurerm`, `google`, `aws` or `oci` provider (subscription, project, account or compartment) is asked once and kept in the module’s `kumoss.yaml` manifest with its variable values; see [Root module manifest](root-module-manifest.md). The providers and scopes are recorded on the session, sent to the iac sidecar on every `init`, `plan`, `apply`, and `import`, and shown in the session detail view. Later requests in the same session send only the session id and the new text.

## How a session runs

**Authorization.** The core checks authorization on every IaC and PR write route via the AuthZEN PDP (`POST /access/v1/evaluation`). With the shipped configuration (`services.authz.enabled: false`) no external check runs at all: the core treats every operation as authorized. When the sidecar is enabled, the core sends the caller’s identity, the action, and each provider scope of the root module to the PDP before proceeding — on a first call inside the session, before the manifest setup saves anything — and never fails open.

**Asynchronous execution.** Every IaC route answers `202 Accepted` with a session id immediately and runs in the background. Progress arrives through server-sent events (`GET /api/v1/events/subscribe/{session_id}`), which the web application streams; a subscription closes after roughly three hours (`orchestration.max_session_events_iteration` polls of 4-5 seconds).

**One operation per session.** The API accepts every request with `202` before the background run starts. If the session already has an operation in flight, or its last round failed, the run never starts: the core logs `Session …​ already has an operation in flight.` or `Session …​ is finished and cannot be resumed.` and nothing changes in the session. The web application prevents this in practice by disabling submission while a run is in progress; a failed session must be replaced by a new one.

**Statuses.** A round moves through `started`, `filtering`, `generating`, `validating`, `report`, `apply`, and ends in `completed`, `uncompleted` (the request was declined or answered without changes), or `failed`.

**Artifacts.** The core uploads artifacts to object storage under `sessions/<session>/rounds/<round>/` — code-change files, plan text, drift reports, and JSON reports — and the session detail view renders them inline, fetched through presigned URLs; nothing is offered as a file download. Panel users can also see them in the admin panel (see [Administer users and locks](../guides/administer-users-and-locks.md)).

**Pull requests.** Creating a pull request is a separate action ("Create Pull Request" in the results view). The core writes a title and description with the small model and opens the pull request from the session branch using the `GIT_TOKEN` credentials. Merging it from the web application calls the merge route, which is blocked while the session is locked.

## Comparing the operating modes

|   | Generate Infrastructure | Partial Drift Remediation | Full Drift Remediation | Partial Import | Full Import |
| --- | --- | --- | --- | --- | --- |
| Core route | `POST /api/v1/iac/generate` | `POST /api/v1/iac/drift` with `is_partial: true` | `POST /api/v1/iac/drift` with `is_partial: false` | `POST /api/v1/iac/import` with `is_partial: true` | `POST /api/v1/iac/import` with `is_partial: false` |
| Minimum operation role (API) | `developer` | `devops` | `devops` | `developer` | `developer` |
| Selectable by roles below `devops` in the UI | yes | no (shown disabled) | no (shown disabled) | no (shown disabled) | no (shown disabled) |
| Request text | required, classified by the filter | required, classified by the drift filter | required by the API, not used for filtering | required, classified by the import filter | fixed "Import all the infrastructure", not used for filtering |
| Reads existing code and state | yes | yes | yes | yes, plus the cloud scope inventory | yes, plus the cloud scope inventory |
| Terraform targets | generated from the diff history | generated from the request | none (whole root) | generated from the diff history | generated from the diff history |
| Drift handling | two-iteration pre-check on session targets | up to `max_drift_reports` iterations | up to `max_drift_reports` iterations | convergence after import, up to `max_drift_reports` iterations | convergence after import, up to `max_drift_reports` iterations |
| Compliance check | yes, when enabled | no | no | no | no |
| Can lock the session | yes (high impact or failed compliance) | no | no | no | no |
| Report type | `generate` | `drift` | `drift` | `import` | `import` |
| Pins a plan | yes | no | no | no | no |
| Enables apply | yes | no | no | no (the state is written during the round) | no (the state is written during the round) |
| Pull request | create and merge from the branch | create and merge from the branch | create and merge from the branch | create and merge from the branch | create and merge from the branch |
