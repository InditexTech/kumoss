# IaC sidecar API

Source: https://inditextech.github.io/kumoss/prerelease/main/reference/api/iac/

The IaC service is a **raw executor** for an IaC engine’s command-line interface. It is the one mandatory sidecar: without it the core cannot validate or apply anything, so `services.iac` has no `enabled` flag.

Contract: `contracts/openapi/iac.v1.yaml`, version 2.1.0. Default endpoint: `http://iac:8082`. Bearer token: the value of the variable named by `services.iac.token_env`, `KUMOSS_IAC_TOKEN` by default, which the bundled implementation reads from the variable of the same name.

Every POST enqueues a **job** that runs exactly one command against the workspace at `workspace_path` and answers `202 Accepted` with a job id immediately. Clients poll `GET /v1/jobs/{job_id}` for progress and the result.

Orchestration is the caller’s responsibility. The service does not sequence commands, interpret plan output, or detect drift: a caller that wants "validate this workspace" submits `init`, then `validate`, then `plan`, and `show` if it needs the plan JSON, as separate jobs, deciding after each one whether to continue. In Kumoss that logic lives in the core.

Jobs targeting the same `workspace_path` run one at a time in submission order. Jobs for different workspaces may run concurrently. A submission is never refused because the workspace is busy — it queues.

> **Note**
> The contract is written in terms of `terraform`, and providers are named by their Terraform provider type. The bundled implementation defaults to **OpenTofu** and selects the engine at runtime with `IAC_BINARY`, so the command it actually runs is `tofu init` unless that variable says otherwise. The flags of the subcommands the service uses are identical across both engines, which is why the contract does not distinguish them. See [Choosing the IaC engine](#choosing-the-iac-engine).

## Endpoints

Ten paths, all under `/v1` except the liveness probe.

| Endpoint | Command it enqueues |
| --- | --- |
| `POST /v1/init` | `init` in the workspace. |
| `POST /v1/validate` | `validate` in the workspace. The workspace must already be initialized. |
| `POST /v1/plan` | `plan -out <plan_file>`, with optional `-target=` filters. |
| `POST /v1/show` | `show -json <plan_file>`. On exit code 0 the result’s `stdout` is the plan JSON. |
| `POST /v1/apply` | `apply <plan_file>` — exactly the changes recorded in that file. |
| `POST /v1/import` | `import <address> <resource_id>`. The resource block for `address` must already exist in the workspace; the engine reports it if not. |
| `POST /v1/import/state-resource-ids` | `state pull`, then the identifiers of the managed resource instances it found. See [Import discovery](#import-discovery). |
| `POST /v1/import/scope-resource-ids` | No engine command at all — a query against the cloud’s own inventory API. See [Import discovery](#import-discovery). |
| `GET /v1/jobs/{job_id}` | Nothing; returns the job’s status and outcome. |
| `GET /healthz` | Nothing; liveness probe, answers `{"status":"ok"}`. |

### Request fields

Every request schema sets `additionalProperties: false`, so sending a field an endpoint does not declare is a `422` rather than a silently ignored no-op.

| Field | Meaning |
| --- | --- |
| `workspace_path` | Absolute filesystem path to the workspace **as the implementation sees it**, 1 to 4096 characters. Required on every POST. In the compose deployment this is a path on the volume mounted into both the core and this service, for example `/workspaces/my-iac_a1b2c3`. |
| `env` | Every endpoint that runs an engine command (`init`, `validate`, `plan`, `show`, `apply`, `import`), optional. Up to 256 environment variables added to the command’s environment, names matching `^[A-Za-z_][A-Za-z0-9_]{0,127}$`, string values. A name the service’s own environment already sets, or a reserved name (`TF_*` but `TF_VAR_*`, `TOFU_*`, `LD_*`, proxies, …​), or a value containing a NUL character, is `422`. May hold secrets. See [Environment and input variables](#environment-and-input-variables). |
| `provider` + `scope_id` | `scope-resource-ids` only, both required. The one scope to list: `provider` is `azurerm`, `google` or `aws`, any other value is `422`. See [Import discovery](#import-discovery). |
| `var_files` | `plan` and `import` only, optional. Up to 64 variable-definition files of the workspace, passed as `-var-file` in the order given, so a later one wins. Each is a path relative to `workspace_path`, 1 to 1024 characters, of any shape (spaces included); an absolute path, a `..` segment or a NUL character is `422`. See [Environment and input variables](#environment-and-input-variables). |
| `vars` | `plan` and `import` only, optional. Up to 1024 input variable values by name, of any JSON type, passed as the last `-var-file`, after `var_files`, so they win over every other source. May hold secrets. See [Environment and input variables](#environment-and-input-variables). |
| `plan_file` | A **filename**, not a path, matching `^[A-Za-z0-9._-]{1,128}$` so it cannot escape the workspace. `plan` writes it; `show` and `apply` read the one a previous `plan` wrote. |
| `targets` | `plan` only. Up to 4096 `-target=` filters. Omitted or empty plans the whole configuration. |
| `address` | `import` only. The Terraform resource address to import into, for example `azurerm_resource_group.main`. |
| `resource_id` | `import` only. The provider-specific identifier of the existing cloud resource, for example an Azure resource ID or an AWS ARN. |

Which endpoint takes which:

| Endpoint | `workspace_path` | `env` | `plan_file` | `targets` | `address` + `resource_id` | `var_files` + `vars` |
| --- | --- | --- | --- | --- | --- | --- |
| `POST /v1/init` | required | optional | — | — | — | — |
| `POST /v1/validate` | required | optional | — | — | — | — |
| `POST /v1/plan` | required | optional | required | optional | — | optional |
| `POST /v1/show` | required | optional | required | — | — | — |
| `POST /v1/apply` | required | optional | required | — | — | — |
| `POST /v1/import` | required | optional | — | — | required | optional |
| `POST /v1/import/state-resource-ids` | required | not accepted | — | — | — | — |
| `POST /v1/import/scope-resource-ids` | required | not accepted; `provider` + `scope_id` required | — | — | — | — |

### Submission responses

A successful submission is `202 Accepted` with a `Location` header pointing at the job resource and this body:

```json
{"job_id": "3f2504e0-4f89-11d3-9a0c-0305e82c3301", "status": "queued"}
```

`status` is always `queued` at submission time. Errors detectable at submission are reported synchronously on the POST:

| Status | Meaning |
| --- | --- |
| `400` | The body could not be parsed at the transport layer — malformed JSON, non-UTF-8 bytes, no `Content-Type`. Implementations may answer with a problem document or a framework-default body; the bundled one returns the latter here. |
| `401` | Missing or invalid bearer token. Carries a `WWW-Authenticate: Bearer` challenge. |
| `403` | The token is valid but not authorized for this endpoint. |
| `404` | `workspace_path` does not exist or is not reachable from the implementation. This is distinct from an engine-level failure, which surfaces in the job result instead. |
| `422` | The body is well-formed JSON but failed schema validation. |
| `503` | The implementation is running but lacks a prerequisite needed to accept jobs at all — no engine binary, no configured state backend. Faults that only surface once the job runs end the job as `failed` instead. |

> **Note**
> **The bundled implementation never emits that `503`.** The contract defines the response, but the reference service reaches the two prerequisite failures by other routes. A missing or unresolvable engine binary is asserted at startup, so the process exits with a configuration error and is never running to answer anything. A missing or wrong `IAC_BACKEND_CONFIG` path is not checked at all and surfaces on `init`, in that job’s `stderr`. Its only `503` is a job-level one — `Service shut down before the job finished.` in the job’s `error` — so it appears on `GET /v1/jobs/{job_id}`, never on a POST. Nor does it ever emit the job-level `504`: it puts no time limit on the engine command, so a hung command stays `running` instead of ending `failed` (see [The job model](#job-model)). Another implementation of the same contract may use the submission-time `503` and the `504`, so a caller must still handle both.

## The job model

`GET /v1/jobs/{job_id}` returns the job. All keys are always present; `started_at`, `finished_at`, `result`, and `error` are null until they become meaningful.

```json
{
  "job_id": "3f2504e0-4f89-11d3-9a0c-0305e82c3301",
  "kind": "plan",
  "status": "succeeded",
  "created_at": "2026-09-21T10:00:00Z",
  "started_at": "2026-09-21T10:00:01Z",
  "finished_at": "2026-09-21T10:02:33Z",
  "result": {"exit_code": 0, "stdout": "...", "stderr": ""},
  "error": null
}
```

`kind` is one of `init`, `validate`, `plan`, `show`, `apply`, `import`, `state_resource_ids`, `scope_resource_ids`. `status` moves through four values:

| Status | Meaning |
| --- | --- |
| `queued` | Accepted, waiting for its workspace’s queue. |
| `running` | The command or query is executing. |
| `succeeded` | The command ran to completion. Inspect `result` — `exit_code` may still be non-zero. |
| `failed` | A service-level fault. Inspect `error`. |

**The two failure planes are deliberately distinct, and a caller must tell them apart.**

- **Engine-level failures are a normal outcome.** The job ends `succeeded` and its `result` carries the process’s `exit_code` (non-zero on failure) with `stdout` and `stderr` passed through verbatim — including the engine’s own provider authentication errors. Failures of the underlying cloud query in a discovery job ride this same plane.
- **Service-level faults** — an unexpected exception, shutdown mid-job, a subprocess timeout where the implementation enforces one — end the job as `failed` with an RFC 7807 problem document in `error` and no result. The problem’s embedded `status` member is the HTTP status an equivalent synchronous API would have returned: `500` for an unexpected execution failure, `504` for a subprocess timeout, `503` for a shutdown before completion. The `504` is part of the contract, but the bundled implementation never produces it: it puts no time limit on the engine command, so a hung command keeps the job `running` indefinitely.

Polling an unknown or expired job is `404`, and a `job_id` that is not a valid UUID is `422`. The bundled implementation keeps terminal jobs in memory for its `job_ttl` (one hour) and holds no job across a restart, so **a client must treat an unexpected `404` as job loss** and resubmit if the work still matters.

The core polls every `services.iac.job_poll_interval` seconds and gives up after `services.iac.job_timeout` (3600 seconds by default). That timeout has to cover both the queue wait and the command itself, and against the bundled implementation it is the **only** limit: when an engine command hangs, the core stops waiting once the timeout elapses, while the job stays `running` and the command keeps running in the sidecar until it exits on its own.

## Environment and input variables

The request mirrors what the Terraform CLI itself takes: the workspace it runs in, environment variables, variable files and input variable values. The service attaches no meaning to them. Deciding which scope a command runs against (a subscription, a project, an account, a compartment) is the caller’s job, done through `env` and `vars`.

- `env` — every engine command. Environment variables added to the command’s environment, for example `ARM_SUBSCRIPTION_ID` or `GOOGLE_PROJECT`. A request may add variables but never replace one: a name the implementation’s own environment already sets (its provider credentials, `PATH`, …​) is rejected with `422`, and so are names that would change the command or the process rather than add to its environment: every `TF_*` and `TOFU_*` except `TF_VAR_*`, `TERRAFORM_CONFIG`, `LD_*`, `DYLD_*`, `BASH_ENV`, `ENV`, `GODEBUG`, `SSL_CERT_FILE`, `SSL_CERT_DIR`, and `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` in any case. A value containing a NUL character is `422` too. Deployments therefore leave scope variables such as `ARM_SUBSCRIPTION_ID` and `GOOGLE_PROJECT` unset on the service and let each request carry them.
- `var_files` — `plan` and `import`, the commands that evaluate the configuration. Variable-definition files of the workspace, passed as `-var-file` in the order given, so a later one wins; Terraform reads them itself on every command. Each is a path relative to `workspace_path`: an absolute path, a `..` segment or a NUL character is rejected with `422`, and a path that resolves outside the workspace (through a symlink) ends the job with exit code 1 without running the engine.
- `vars` — `plan` and `import`. Input variable values by name, of any JSON type. The implementation writes them to one variables file passed as the last `-var-file`, after `var_files`, so they win over every other source; the files Terraform loads on its own (`terraform.tfvars`, `*.auto.tfvars`) still apply underneath. Since they arrive as a file, a value for a variable the configuration does not declare is only a warning.

`env` and `vars` may hold secrets. An implementation must not log or persist their values, nor write them inside `workspace_path`, which may be committed or shared. The bundled implementation logs only the names in `env`, and writes `vars` to an owner-only temporary file outside the workspace for the duration of the command.

### How the core fills them

Generated provider blocks do not name a scope, so the core points every command at the session’s scopes itself. Each scoped provider of the root module becomes either an environment variable the provider reads as a setting, or an input variable the code passes on:

| Provider | Field | Name | Scope it sets |
| --- | --- | --- | --- |
| `azurerm` | `env` | `ARM_SUBSCRIPTION_ID` | subscription |
| `google` | `env` | `GOOGLE_PROJECT` | project |
| `aws` | `vars` | `aws_account_id` | account |
| `oci` | `vars` | `compartment_ocid` | compartment |

The `env` entries go with every engine command except the import discovery ones. `plan` and `import` also get the optional var files picked in the root module’s [manifest](../root-module-manifest.md) as `var_files`, in the order picked, and its answers as `vars`, with the scope variables last, so no configured value can retarget the scope.

An OCI compartment is a resource argument: the variable fills the `compartment_ocid` variable the code passes to its resources. An AWS account is implicit in the credentials the provider resolves, so nothing redirects a command to one: the variable fills the `aws_account_id` variable the code passes to the provider’s `allowed_account_ids`, which makes the provider refuse to run in any other account. Generated code declares that variable and passes it on; code that does not is not protected. An existing module with a bare `provider "aws" {}` gets only an "undeclared variable" warning and runs in whatever account the service’s credentials belong to, so such a module must declare `aws_account_id` and set `allowed_account_ids = [var.aws_account_id]`, or the deployment must run one IaC service per AWS account. Generated provider blocks never assume a role.

Any other provider (`kubernetes`, `vsphere`, `random`, …​) gets nothing: a Kubernetes namespace or a vSphere datacenter is a resource or data-source argument the code names itself, and the provider runs against whatever the deployment’s ambient credentials and configuration select. Making those agree with the intended target is the deployment’s responsibility.

`ARM_SUBSCRIPTION_ID` is also the `azurerm` backend’s, so `init` resolves the state storage account in the `azurerm` scope’s subscription. A deployment keeping state outside that subscription has to name `subscription_id` in its backend configuration; see [Backend minimums](../terraform-providers.md#backend-minimums).

`POST /v1/import/scope-resource-ids` takes no `env`: it launches no subprocess. Its `scope_id` is the argument of the inventory query itself — the subscription, project, or account whose contents are listed.

## Project

Every request may carry a `Kumoss-Project` header naming the project the workspace belongs to, as the user identified it (for example `sistemas-kumoss-rsg-esc1-dev`). The core has already checked, through the [mapping sidecar](mapping.md), that it names the repository the workspace was checked out from. An IaC service implementation may pick the credentials the command runs with by it (for instance, reading them from the project’s own secret store) and reject a project it cannot serve with `403`; it must not echo the credentials back. Without the header, or in an implementation that ignores it, commands run with the implementation’s own environment. The header is never a credential itself.

The core sends it on every call of a session whose first call carried a `project_identifier` (see [Core API](core.md#infrastructure-as-code)): `init`, `validate`, `plan`, `show`, `apply`, `import`, both import discovery endpoints and job polling. Sessions without one send no header. The bundled implementation ignores it.

## Versioning

Contract 2.1.0 is additive: it adds the optional `Kumoss-Project` request header (see [Project](#project)). Implementations of 2.0.0 keep working unchanged.

Contract 2.0.0 is a breaking change from 1.x:

- The request is a plain description of a CLI invocation. The single required `scope_id` + `terraform_provider` pair on `init`, `plan`, `apply` and `import`, and the `variables` field of `plan` and `import`, are gone. Every engine command takes an optional `env`, and `plan` and `import` take an optional `vars`; `var_files` stays, now with any path shape inside the workspace. The service no longer knows any provider: the core maps each scope to `env` or `vars` itself.
- The bundled implementation no longer checks the AWS account with STS before `init`, `plan`, `apply` and `import`. The provider’s `allowed_account_ids` refuses any other account only in code that passes `var.aws_account_id` to it, as generated code does; existing modules need that line, or one IaC deployment per AWS account.
- `/v1/import/scope-resource-ids` takes `provider` (one of `azurerm`, `google`, `aws`) instead of `terraform_provider`, and rejects any other provider with `422` instead of ending the job with exit code `2`.

A custom IaC implementation must be updated together with the core; see [Upgrade notes](../../guides/upgrade-notes.md).

## Import discovery

Two endpoints answer the question "what already exists here that Terraform does not manage yet?" without running a state-mutating command. Both follow the job model, and on success both put a JSON array of identifier strings in the result’s `stdout` as a string, the way `show` returns the plan JSON, so a caller reads it with one JSON parse. The implementation normalizes both lists so they are directly comparable, and a caller typically diffs them to decide which existing resources still need an `import` job.

`POST /v1/import/state-resource-ids` runs `state pull` and extracts the provider-assigned identifier of every managed resource instance in the state — its `arn` attribute when it has one, otherwise its `id` — deduplicated. An instance with neither contributes nothing. An empty state answers `[]`. A `state pull` that exits 0 but prints something other than a state document ends the job with exit code 1 and `state pull returned an unparsable state document`; a non-zero `state pull` is passed through with its own exit code, its `stderr`, and an empty `stdout`. The workspace must already be initialized.

`POST /v1/import/scope-resource-ids` talks to each cloud’s inventory API directly over HTTPS. No `az`, `gcloud`, or `aws` binary is involved, and none is present in the bundled image. Tokens come from the official auth libraries reading the same `ARM_*`, `GOOGLE_*`, and `AWS_*` variables the engine’s providers use, so most deployments that can run `plan` can run discovery unchanged.

| `provider` | Source | Scope is |
| --- | --- | --- |
| `azurerm` | Azure Resource Graph | subscription ID |
| `google` | Cloud Asset Inventory `searchAllResources`, plus Resource Manager `projects.get` and `getIamPolicy` | project ID |
| `aws` | Resource Explorer `ListIndexes`, `GetDefaultView`, `ListResources` | account ID |

Any other `provider` — `oci`, `kubernetes`, `vsphere` or anything else — is rejected at submission with `422`: those providers have no inventory query.

The core calls this endpoint once per scope of the session’s root module whose provider is one of the three above, and merges the results; a module with none of them has nothing to list. See [Import infrastructure](../../guides/import-infrastructure.md).

### What the listing leaves out

Resources whose lifecycle belongs to another control plane are excluded at the query, so the caller never sees them. Importing them would put Terraform in a fight it loses.

**Azure** — resource groups carrying a `managedBy` (Databricks, HDInsight, Batch), AKS node resource groups (`MC_*`), and `NetworkWatcherRG`, both names matched case-insensitively, plus everything inside them, role assignments scoped into one of those groups included. Also every `microsoft.alertsmanagement/smartdetectoralertrules` row, not only App Service’s, and any resource carrying a `hidden-link*` tag. The tag filter matches the serialized tags, so a tag **value** containing `"hidden-link` drops the row too, and it is applied to resources only — resource groups and role assignments are not tag filtered.

**GCP** — the project asset itself, both the Resource Manager and the
Compute one; anything labeled goog-, which covers GKE-created
disks and `goog-terraform-provisioned`; resources whose name ends in
a `gke-` segment, meaning node instances, instance groups,
templates, and firewall rules; and Dataproc, Cloud Functions, Cloud
Run, and Cloud Build staging buckets. The `gke-` test is on the last
path segment and ignores the asset type, so a resource of your own
whose final segment starts with `gke-` is dropped as well.

**AWS** — every `ec2:network-interface`, because elastic network
interfaces are almost always created by another service (Lambda,
RDS, ELB, EKS) and are imported with their owner rather than on
their own; service-linked and AWS SSO reserved IAM roles; anything
tagged `aws:*` (CloudFormation and CDK stacks), `eks:*`,
kubernetes.io/, `k8s.io/`, alpha.eksctl.io/, or the AWS Load
Balancer Controller’s `elbv2.k8s.aws/`, ingress.k8s.aws/, and
`service.k8s.aws/`; and resources owned by another account that the
view can see.

### Identifier normalization

The service, not the caller, decides the identifier shape.

- **Azure** emits full ARM resource IDs, plus resource-group and role-assignment IDs. ARM IDs are case-insensitive in their provider and type segments, so compare them case-insensitively against state.
- **GCP** emits asset names with the `//service.googleapis.com/` prefix stripped and any `projects/<number>` rewritten to `projects/<project-id>`, because Cloud Asset Inventory reports some services by project number while Terraform IDs use the id. The number comes from the `projects.get` call; if the answer carries no `projectNumber` the rewrite is skipped silently and those names keep the number they arrived with. Project IAM produces one entry per role and member in the provider’s own space-delimited form, `<project-id> <role> <member>`, which is both the `id` `google_project_iam_member` stores in state — so the two listings line up — and the identifier `import` takes verbatim. `deleted:` members are dropped, and so is every `*.gserviceaccount.com` member that does not end in `@<project-id>.iam.gserviceaccount.com`: Google’s own service agents, and with them any service account owned by a different project. Only the listed project’s own service accounts survive. A binding with no role, and an asset with no name, are skipped without comment.
- **AWS** emits ARNs. `POST /v1/import/state-resource-ids` prefers a resource’s `arn` attribute over its `id` for exactly this reason, so the two lists line up. That preference is not AWS-specific — the endpoint takes no provider, so it applies to every state document, a no-op for `azurerm` and `google` resources, which expose no `arn`.

### Prerequisites and permissions

- **Azure** — `Reader` on the subscription is enough. Resource Graph needs no separate enablement.
- **GCP** — enable `cloudasset.googleapis.com` and `cloudresourcemanager.googleapis.com` on the project that owns the credentials. No `x-goog-user-project` header is sent, so quota and API enablement are evaluated there, not on the project being listed. On the listed project the identity needs `roles/cloudasset.viewer` and `roles/viewer`, which grants the `resourcemanager.projects.get` and `resourcemanager.projects.getIamPolicy` the lister calls. `projects.get` runs first and is not optional — it resolves the project number the asset names are rewritten with, so a `403` there fails the whole listing.
- **AWS** — **Resource Explorer must be enabled for the account.** Create an aggregator index in one region, a local index in every region you want discovered, and a default view in the aggregator region; the console’s quick setup creates all of these. A region with no local index contributes nothing, and the service checks only that the aggregator index and the default view exist. Then grant the identity `sts:GetCallerIdentity`, `resource-explorer-2:ListIndexes`, `resource-explorer-2:GetDefaultView`, and `resource-explorer-2:Search` — the last of which is what authorizes the `ListResources` call, since that call has no IAM action of its own. `ListIndexes` is called in `AWS_REGION` and the other two in the aggregator’s region, so the grant has to be effective in both, and `GetDefaultView` needs an index in the region it is called in. Without an aggregator index or a default view the job ends with exit code 1 and `AWS Resource Explorer is not enabled for account`; a missing permission produces a different message naming the call that was denied. The default view must also expose tags, because the tag exclusions above read the rows' `tags` property and a view that leaves it out makes every one of them silently do nothing. Finally, `AWS_REGION` or `AWS_DEFAULT_REGION` must be set in the environment — it is where the index lookup starts, and a region that only a profile or `~/.aws/config` names does not count. Only the account the ambient credentials belong to can be listed; a `scope_id` naming another account is refused before any Resource Explorer call.

### Known gaps

- Azure Resource Graph’s coverage of child resources is type by type, and the service emits whatever it returns. Some child types are rows and are listed (`microsoft.compute/virtualmachines/extensions`, `microsoft.sql/servers/databases`); others, such as subnets and network security group rules, are not indexed at all, and only the parent’s ID appears. Consult Resource Graph’s supported-types reference before assuming a child resource will show up.
- A few GCP resource types have a Terraform identifier shape that differs from the normalized asset name. `google_project_service` is the known case.
- GCP conditional IAM bindings are emitted without their condition.
- GCP drops any bound service account that does not belong to the listed project, so a shared identity from another project is missing from the listing even though its binding is importable. Rebuild those by hand.
- An AWS ARN is not the import identifier for most resource types: `aws_instance` takes the instance ID, `aws_s3_bucket` the bucket name. Turning an ARN into the argument for `POST /v1/import` is the caller’s job.
- ARM resource IDs are reported exactly as Resource Graph returns them, and providers disagree about the casing of the `resourceGroups` segment. Diffing an Azure listing against state can therefore report a difference that is only a difference in case, which AWS and GCP listings do not do. The service does not normalize the casing, because lowercasing an ARM ID can make it unusable as the `resource_id` argument to `POST /v1/import`.
- Each `scope_id` is checked for shape before anything else. Azure wants a subscription GUID, and GCP accepts modern project ids only, so a legacy domain-scoped id such as `example.com:my-project` is rejected. Either rejection happens before a token is fetched and ends the job with exit code 1.
- Azure sovereign clouds, the `az login` and CI-injected OIDC request-URL flows, and the `ARM_CLIENT_ID_FILE_PATH` and `ARM_CLIENT_SECRET_FILE_PATH` credential forms are not supported for discovery, although provider commands still accept all of them. The credential cases at least say so — `no Azure credentials configured for scope discovery` — but `ARM_ENVIRONMENT` is not read at all, so a sovereign deployment fails against the public endpoints rather than being told the cloud is unsupported.
- Each cloud is paged to a bounded number of requests: 100 pages for Azure, 200 for GCP and AWS. A scope large enough to exceed that ends the job with exit code 1 rather than truncating the list silently. Resource Graph’s own `resultTruncated` flag is treated the same way.
- The service itself never retries a cloud call, throttling included. On Azure and GCP a single `429` mid-paging ends the job with exit code 1 and discards the pages already collected; Resource Graph’s per-tenant quota makes that the most likely failure on a large subscription. Retry the request. AWS is the partial exception: the boto3 client is configured with timeouts only, so botocore’s default retry mode still retries throttled and transient calls a few times before the same failure surfaces.

## State backend

The service does not choose where state goes. `init` reads the backend from the workspace it is handed, and preparing that workspace is the caller’s job. Kumoss’s core writes a `backend_override.tf` into the workspace before calling `init`, pinning state to the object store it already holds credentials for. The engine merges `*_override.tf` over the rest of the configuration, so an override both introduces a backend where the workspace declares none and replaces one that it does declare — any caller can use the same trick.

`IAC_BACKEND_CONFIG` is the escape hatch for a deployment that owns the decision instead. Set it to the path of a backend configuration file, `.hcl` or `.tfbackend`, and `init` runs with `-backend-config=<path>`, with the backend **type** still coming from the workspace’s own `terraform { backend }` block. The path is either absolute, for a file mounted into the container, or relative to the workspace, for one the target repository carries at a fixed place. Unlike the engine binary, the service does not check it at startup: under the second form the file exists only once a repository has been cloned into a workspace, so a wrong path fails on `init`, in that job’s `stderr`. The values in this file win over the core’s `backend_override.tf` key by key, and the override’s remaining keys survive the merge, so do not combine the two: set `storage.terraform_state_bucket: ""` whenever `IAC_BACKEND_CONFIG` is set. See [Configure state backends](../../guides/configure-state-backends.md).

**Reinitialization.** `init` always runs `-reconfigure`, so a workspace whose backend changed between calls is rebound to the new one instead of failing with "Backend configuration changed", which `-input=false` could not answer interactively. State already in the target backend is adopted; state held under the previous backend is **not** migrated. Move it yourself if it matters.

The full picture, including which of the three models to pick, is in [Configure state backends](../../guides/configure-state-backends.md).

## Choosing the IaC engine

The bundled image ships both engines and `IAC_BINARY` selects one at runtime, with no rebuild needed to switch:

- **OpenTofu 1.12.6** (MPL-2.0) — the default, `IAC_BINARY=tofu`. Installed from the official minimal OpenTofu image, pinned by digest.
- **HashiCorp Terraform 1.16.0** (BUSL-1.1) — `IAC_BINARY=terraform`. Fetched at build time and checksum-verified. Use of it is subject to its license terms.

The service itself is engine-agnostic: it only shells out to `init`, `validate`, `plan`, `show`, `apply`, `import`, and `state pull`, whose flags are identical across both engines, so any Terraform-compatible engine on `PATH` or at an absolute path works.

Three things to know when pointing a workspace previously managed by Terraform at the default OpenTofu engine:

- Providers resolve from `registry.opentofu.org`. Hostless sources such as `hashicorp/azurerm` work unchanged, but allow that egress alongside or instead of `registry.terraform.io`.
- A repository with a committed `.terraform.lock.hcl` generated by Terraform may need one `tofu init -upgrade` to regenerate provider checksums. The failure, if any, surfaces in the `init` job’s `stderr`.
- State remains readable in both directions until OpenTofu first applies. After that, going back to Terraform requires restoring a state backup — see OpenTofu’s [migration guide](https://opentofu.org/docs/intro/migration/).

## Workspace and runtime ownership

The service operates on `workspace_path` as visible **inside** its own container. The contract makes no assumption about how the workspace got there. The compose deployment mounts a named `workspaces` volume at `/workspaces` in both the core and the IaC containers, so the core writes the cloned repository there and references the same path when submitting jobs. Other deployments may use a PersistentVolumeClaim, an NFS mount, object storage, or an upload endpoint — same contract, different mechanics.

The bundled image runs as an unprivileged user, `kumoss`, uid and gid `10001` by default, set by the `KUMOSS_UID` and `KUMOSS_GID` build arguments. The engine executes provider plugins and provisioners from generated code, so it must not run as root.

Because the engine writes `.terraform/`, `.terraform.lock.hcl`, plan files, and state next to the configuration, **workspace directories must be writable by that uid**. In the compose stack this holds because the core image is built with the same two build arguments and also runs as `kumoss`, so everything the core clones is owned by the same user. Override the two arguments together or not at all.

- **Existing volumes.** A `workspaces` volume created by a stack that ran as root keeps root-owned directories the engine can no longer write to, and `plan` then fails with `permission denied` on the state or plan file.
- **Other deployments.** The requirement does not change with the topology: whatever backs the shared workspace must be owned by the unprivileged user the images were built with, and every component that stages repositories into it must run as that same identity. How a platform expresses that — a pod security context, export options, a one-off `chown` — is deployment-specific; the ownership itself is not.
- **Provider credentials.** Credential files you mount must be readable by uid `10001`.

## Configuration

The bundled implementation reads four groups of variables.

| Variable | Required | Meaning |
| --- | --- | --- |
| `KUMOSS_IAC_TOKEN` | no | Bearer token clients must present. Blank disables the check entirely. |
| `IAC_BINARY` | no | Name or absolute path of the engine CLI. Default `tofu`; set `terraform` for the bundled Terraform. |
| `IAC_BACKEND_CONFIG` | no | Path to a backend configuration file `init` passes to `-backend-config`. Not validated at startup. Unset, the backend comes from the workspace itself. |
| `ARM_*`, `GOOGLE_*`, `AWS_*`, `OCI_*` | no | Provider credentials, read directly by the engine’s providers and identical for OpenTofu and Terraform. Provide whichever your modules need; without them `plan` and `apply` fail with the engine’s own authentication errors in the result’s `stderr`. Leave scope variables such as `ARM_SUBSCRIPTION_ID` and `GOOGLE_PROJECT` unset: each request carries them in `env`, which may add variables but never replace one the service already has. |

Everything else is a property of the service rather than of a deployment: `job_ttl`, how long a terminal job stays pollable, and `log_level`. The per-cloud minimum sets and every credential variable are in [Terraform providers](../terraform-providers.md); [Cloud credentials for the IaC engine](../environment-variables.md#iac-cloud-credentials) covers how they reach the container.

## Conformance

The implementation-agnostic Schemathesis suite at `contracts/conformance/iac/` runs against any implementation of this contract, in-tree or your own. Point `--service-url` at a running instance:

```bash
cd contracts/conformance/iac
uv sync
uv run pytest \
  --service-url=https://iac.your.example \
  --service-token=$YOUR_TOKEN
```

`--service-token` is needed only if the implementation enforces authentication. Both values may also come from `KUMOSS_IAC_URL` and `KUMOSS_IAC_TOKEN`.

The suite generates requests from the OpenAPI document and checks that every status the service answers is one the contract documents for that operation, and that response bodies match the declared schemas. It does not check that every documented status is reachable — a status the implementation never emits, such as the submission-time `503`, leaves the run green. Nor does it check that the commands the jobs run produce accurate output for your modules, cloud-provider authentication semantics, or behavior under concurrency.

The bundled implementation has its own unit test suite, separate from this one; see [Development](../../guides/development.md).

## Next steps

- [Configure state backends](../../guides/configure-state-backends.md) for the three ways state can be pinned.
- [Terraform providers](../terraform-providers.md) for the credential variables each cloud needs.
- [Deploy to production](../../guides/deploy-to-production.md#iac-mandatory) for why a production deployment should implement this contract rather than harden the bundled image.
