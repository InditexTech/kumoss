# Deploy to production

Source: https://inditextech.github.io/kumoss/prerelease/main/guides/deploy-to-production/

This guide is for teams deploying Kumoss for shared organizational use. It explains what a production deployment consists of, which decisions apply to each component, and which settings and secrets you must supply. It does not repeat the field-by-field references; it points at them:

- [Configuration reference](../reference/configuration.md), for every `config.yaml` field.
- [Environment variables and secrets](../reference/environment-variables.md), for every core and sidecar variable.
- [LLM providers and models](../reference/llm-providers.md), for LLM providers and credentials.
- [Enable authentication](enable-authentication.md) for authentication.
- [Monitor with Langfuse](monitor-with-langfuse.md) for tracing.
- [Customize prompts](customize-prompts.md) for the prompt registry.
- [HTTP APIs](../reference/api/index.md) for the sidecar contracts in `contracts/openapi/` and their conformance suites in `contracts/conformance/`.

Everything in this guide describes the implementation as it exists in the repository today. Where a capability is a recommendation rather than something the repository provides, it is labeled as such.

This entry page covers what production means, the reference topology, the sidecars as integration boundaries, and the `config.yaml` checklist. The credentials, networking, hardening, and operational detail live on four child pages, each covering one step of the deployment sequence.

## At a glance

If you read nothing else, these are the production decisions this guide expands on:

| # | Decision | Where |
| --- | --- | --- |
| 1 | Run one core replica, one IaC sidecar per shared workspace volume; there is no multi-replica mode | [Runtime and scaling constraints](production/hardening.md#runtime-and-scaling-constraints) |
| 2 | Enable OIDC; a blank issuer makes every caller a fully privileged user | [Authentication (OIDC)](production/secrets-and-credentials.md#authentication-oidc) |
| 3 | Treat the four sidecars as integration boundaries: implement IaC to your requirements, implement mapping and authorization yourself or leave them disabled, integrate notifications | [Sidecars as production integration boundaries](#sidecars-as-production-integration-boundaries), below |
| 4 | Move every secret to a secret store; keep the variable names | [Secrets inventory](production/secrets-and-credentials.md#secrets-inventory) |
| 5 | Use managed PostgreSQL, Redis, object storage (S3, Azure, or S3-compatible), and a persistent, access-controlled Langfuse; Langfuse is required at boot | [Data services and persistence](production/operations.md#data-and-persistence) |
| 6 | Reproduce the ingress rules: SSE path unbuffered, the Langfuse UI on its own protected host or port, public object-storage endpoint, CORS origin, IdP redirect URIs | [Networking and TLS](production/networking-and-tls.md) |
| 7 | Give the IaC engine a scoped workload identity and container execution controls; decide who owns the Terraform state backend | [IaC (mandatory)](#iac-mandatory), below; [Cloud credentials for the IaC engine](production/secrets-and-credentials.md#cloud-credentials); [Configure state backends](configure-state-backends.md) |
| 8 | Review the seeded prompts before the first user session; they encode a generic policy | [Hardening checklist](production/hardening.md#hardening-checklist) |
| 9 | Back up before upgrading: the core migrates the database at startup, seeds never overwrite curated prompts, `environment` is a prompt tag | [Backups and upgrades](production/operations.md#backups-and-upgrades) |

The Compose file is the reference topology. On Kubernetes, the Helm chart in `charts/kumoss` ([Deploy with Helm](deploy-with-helm.md)) translates it for you; on any other platform you translate it yourself.

## What production means for Kumoss

Kumoss plans and applies infrastructure with real cloud credentials, pushes to your repositories, and sends every prompt, plan, and generated file to a tracing backend. A production deployment therefore has to control who can reach it, which cloud identity it acts with, where its data lives, and how it is operated.

Production is **not** the local Compose stack with `environment: production`. That field only selects the Langfuse environment traces are recorded under and the prompt label. It enables no authentication, no authorization, and no stricter default.

The differences from [Quickstart](../quickstart.md), in one table:

| Area | Local/non-production | Production |
| --- | --- | --- |
| Platform | Docker Compose on one host | A production platform such as Kubernetes, with the bundled Helm chart or expressed by you from the reference topology below |
| Authentication | May stay disabled | **OIDC enabled**; nothing else is acceptable because a blank issuer makes every caller a `devops` + panel `admin` user |
| Sidecars | Bundled IaC, optionally bundled notifications | All four treated as integration boundaries: reviewed, configured, hardened, replaced or implemented where needed |
| Secrets | Gitignored `.env` files | Kubernetes Secrets or an equivalent secret manager, injected as environment variables |
| Data services | Bundled PostgreSQL, Redis, RustFS, Langfuse on local volumes, with the well-known default credentials the samples ship | Managed or operated services with persistence, backups, access control, and credentials from your secret store |
| Terraform state | Kumoss-managed state in the bundled RustFS by default, or each repository’s own backend if you set `storage.terraform_state_bucket` to `""` | A deliberate choice of owner: the repositories' own backends, a Kumoss-managed bucket on `S3`/`STORAGE_ACCOUNT`, or one central backend file mounted into the sidecar ([Configure state backends](configure-state-backends.md)) |
| Networking | Plain HTTP on `localhost` | TLS, a real origin, an ingress that handles server-sent events, a protected Langfuse, a public object-storage endpoint |

The repository provides the container images, `docker-compose.yml` as the reference topology, a Helm chart for Kubernetes ([Deploy with Helm](deploy-with-helm.md)), and the OpenAPI contracts and conformance suites for the sidecars. It does not provide Kustomize overlays, Terraform modules for the platform itself, or a multi-replica execution model. The chart wires the stack together, but the production decisions on this page (managed data services, identity, TLS, hardening) remain yours to make through its values.

## Reference topology

The Compose stack defines nine services on one network. In production each row below is a deployment decision; the mapping and authorization rows are services you provide yourself, because Kumoss ships only their contracts. Every image built from a Dockerfile in this repository is also published for each release as `ghcr.io/inditextech/kumoss-<image>` (`core`, `iac`, `notifications`, `proxy`, `searxng`); see [Images and configuration delivery](production/networking-and-tls.md#images-and-config-delivery).

| Component | Reference image | Must be reachable by | Persistence | Production decision |
| --- | --- | --- | --- | --- |
| Core API | `core/Dockerfile` (Python 3.15, port 8000, user `kumoss` 10001) | Ingress (`/api`), nothing else | Shared workspace volume | Run **one replica** (see [Runtime and scaling constraints](production/hardening.md#runtime-and-scaling-constraints)). Inject `config.yaml` at build time or mount it at `KUMOSS_CONFIG`. |
| Web application and edge | `nginx/Dockerfile` builds the React app and serves it; forwards `/api` and the SSE path on port 80, object storage on port 9000, and the Langfuse UI on port 3000 | Users | none | Keep it, or serve the built bundle from your own ingress. Reproduce its routing rules ([Networking and TLS](production/networking-and-tls.md)). |
| PostgreSQL (core) | `postgres:17` | Core | **Required** | Managed PostgreSQL recommended. Set `KUMOSS_SQL_DATABASE_URL`. |
| Redis | `redis:8.8` | Core | Not required (cache) | Managed Redis or in-cluster. Must be reachable when the core boots. |
| Object storage | `rustfs/rustfs:latest` | Core (SDK) and **browsers** (presigned URLs) | **Required** | Prefer AWS S3 or an Azure Storage Account through `storage.provider`; RustFS or another S3-compatible store is also supported. |
| Langfuse | `langfuse/langfuse` and `langfuse/langfuse-worker` 4.83.0, UI on port 3000 (the stock image cannot be served under a path) | Core (OTLP traces and prompt API, with the project’s API key pair), operators (UI, behind Langfuse’s own login) | **Required** (through its PostgreSQL, ClickHouse, Redis, and a bucket) | Operate it with persistence and access control, or use a Langfuse you already run and point `telemetry.langfuse_url` at it. It is required at core start-up. |
| PostgreSQL (Langfuse) | `postgres:17` | Langfuse | **Required** | Managed PostgreSQL recommended; set Langfuse’s `DATABASE_URL`. |
| ClickHouse (Langfuse) | `clickhouse/clickhouse-server:26.3.66.4` | Langfuse | **Required** (holds the traces) | Single node is enough to evaluate; managed ClickHouse or an operator in production. |
| Redis (Langfuse) | `redis:8.8` with `--maxmemory-policy noeviction` | Langfuse (job queue) | **Required** | Separate from the core’s Redis: a queue must never evict, while the core’s Redis is a cache. |
| Bucket (Langfuse) | A `langfuse` bucket on the object-storage service | Langfuse (raw events, media) | **Required** | Langfuse does not create it: Compose’s one-shot `langfuse-bucket` service and the chart’s init container do. Any S3-compatible bucket works. |
| IaC sidecar | `services/iac/Dockerfile` (OpenTofu 1.12.6, Terraform 1.16.0; port 8082; user `kumoss` 10001) | Core only | Shared workspace volume | **Mandatory.** **As a starting point** — harden the image and container, or implement the contract yourself to your organization’s requirements. |
| Mapping sidecar | Bundled prefix mapper (`services/mapping`), or your implementation of the mapping contract | Core only | None: it holds no data and calls nothing | Set `MAPPING_PREFIX_IDENTIFIER`, or replace it with an implementation backed by your catalog. |
| Notifications sidecar | `services/notifications/Dockerfile` (port 8080, user `kumoss` 10001) | Core only | none | Use the bundled Slack implementation with a production webhook, or replace it. |
| Authorization sidecar | None bundled; your implementation of the authorization contract | Core only | Up to your implementation | Implement it against your entitlement source, or leave it disabled. |

The Kumoss-built core, iac, and notifications images run as the unprivileged `kumoss` user, uid/gid 10001. The `nginx/Dockerfile` proxy image is the exception: it has no `USER` directive and starts as root, dropping privileges only for its worker processes; give it a non-root base image or a Kubernetes `runAsNonRoot`/`securityContext` treatment if your policy requires the master process itself to be non-root.

Two volumes matter beyond databases:

- **The shared workspace** (`/workspaces` in both the core and IaC containers, `paths.upload_folder`). The core clones repositories there and the IaC sidecar runs the engine against the same paths. It must be **one filesystem mounted read-write by both containers at the same path**, owned by uid/gid `10001`. On Kubernetes that means a `ReadWriteMany` volume or the two containers on one node sharing a `ReadWriteOnce` volume, with a matching `fsGroup`/`runAsUser`; the Helm chart sets both up (`workspaces.*`). Contents are ephemeral (each run’s directory is deleted afterwards), but the pinned plan of every session lives there between a generate round and its apply, so the volume must survive pod restarts.
- **Langfuse’s PostgreSQL database**, which holds your curated prompts (and Langfuse’s users and API keys); its ClickHouse holds the traces. Losing the PostgreSQL database means re-seeding from the repository defaults and losing every prompt edit.

## Sidecars as production integration boundaries

Each sidecar is an OpenAPI contract. The core calls it with a bearer token from the environment variable named by `services.<name>.token_env`, and the sidecar validates that token. Any implementation of the contract can be used by changing `services.<name>.endpoint`. Use the conformance suites in `contracts/conformance/` to verify a replacement; every page under [HTTP APIs](../reference/api/index.md) carries the command for its own sidecar.

Common rules for every **enabled** sidecar:

- Set a distinct, random bearer token (for example `openssl rand -hex 32`) on **both** sides. The core refuses to boot when the IaC sidecar’s or an enabled optional sidecar’s token variable is empty, or when an optional sidecar has `enabled: true` but a blank `endpoint`. On the sidecar side, an empty token disables the check entirely, which is never acceptable in production.
- The bundled IaC and notifications sidecars compare tokens in constant time, but they remain simple reference services. Keep every sidecar on a private network segment reachable only by the core, and never expose one through the ingress.
- The `services.<name>.timeout` field is honored by the IaC, notifications, and authorization clients; the mapping client uses a fixed budget of 10 seconds.
- Every sidecar exposes `GET /healthz` for liveness probes.

### IaC (mandatory)

The bundled executor is **a starting point, not production-ready**: harden the image and container (the checked-in compose applies no hardening), review the credential pass-through, or implement the contract yourself. It is functionally complete (it runs every command the core needs), but it encodes no organizational policy: it executes provider plugins from generated HCL with whatever identity is in its environment, on a shared filesystem, with no approval step, no engine timeout, and in-memory job state.

For production the recommendation is to **implement the IaC contract ([`contracts/openapi/iac.v1.yaml`](../reference/api/iac.md)) according to your organization’s requirements**, not only to harden the bundled image. Typical reasons: running the engine on your existing Terraform or OpenTofu execution platform, using a workspace and state strategy other than a shared volume, enforcing per-project cloud identities, adding policy or approval hooks around `plan` and `apply`, auditing every command, or supporting clouds and CLIs the bundled image does not include. The contract is small (one command per asynchronous job, polled by the core), and the [conformance suite](../reference/api/iac.md#conformance) in `contracts/conformance/iac/` verifies a replacement.

If you nevertheless start from the bundled image, its **identity and execution environment** are the security decisions you must make:

- **Cloud identity.** The engine reads whatever credentials the provider supports from the container environment (`ARM_*`, `GOOGLE_*`, `AWS_*`, mounted files). Use a workload identity (Kubernetes service account federation, pod identity, instance roles) scoped to the projects Kumoss may change, rather than static keys. Missing credentials do not stop the container; the engine fails at `plan` or `apply` with its own error.
- **Execution controls.** The image already runs as an unprivileged user. The checked-in Compose file applies nothing else. For production, run the container with all Linux capabilities dropped, `no-new-privileges`, a read-only root filesystem with writable `/tmp` and `/home/kumoss`, and CPU, memory, and process limits. These were validated on a feature branch of this repository but are **not** part of the checked-in Compose file; treat them as a requirement you implement on your platform.
- **No engine timeout.** The sidecar does not bound the engine process itself; `services.iac.job_timeout` in the core (default one hour per job) is the only bound. Set it deliberately.
- **Egress.** `init` downloads providers from `registry.opentofu.org` (or `registry.terraform.io` when `IAC_BINARY=terraform`), and `plan`/`apply` reach your cloud APIs. Corporate TLS inspection of the registry host breaks provider downloads unless the CA is mounted into the container.
- **Jobs are in memory.** A restart forgets queued and finished jobs; run one instance per shared workspace and do not scale it horizontally.
- **Engine choice.** `IAC_BINARY=tofu` (default) runs OpenTofu; `terraform` runs the bundled HashiCorp Terraform 1.16.0, which is BUSL-1.1 licensed and makes your use subject to its terms.
- **State backend.** The sidecar is always the process that *executes* the backend, so it always needs reach to it and credentials for it — whichever model you pick. By default (`storage.terraform_state_bucket` set to `kumoss-terraform-state`, as shipped) the core configures it: state goes to that bucket in the same object store as artifacts, keyed per project, and the sidecar needs network reach to `storage.endpoint_url` plus, where the rendered block omits static keys, its own credentials for the bucket. Set `storage.terraform_state_bucket` to `""` to leave the backend to each target repository instead, with no Kumoss configuration involved. For one central backend defined outside Kumoss, mount a file and point `IAC_BACKEND_CONFIG` at it. All three models: [Configure state backends](configure-state-backends.md).
- **Blast radius of the sidecar’s environment.** `KUMOSS_IAC_TOKEN` and every other variable in the IaC sidecar’s environment are reachable by the provider plugins the generated HCL invokes, and by any `local-exec` provisioner in that HCL — generated code runs with the same privileges as the sidecar process. With `orchestration.enable_compliance_checker` on, the general compliance policy’s `command_execution` rule denies a `null_resource` or a provisioner on any resource the plan creates or updates, and any `data "external"` in the configuration, repository code included, so the round is locked before it is applied. It judges the plan, after the fact: a `data "external"` program has already run in the sidecar when the plan is made, a provisioner on a resource the round leaves untouched is not flagged, and with the checker off nothing checks any of them. The sidecar does not inspect the HCL it runs, and no allowlist restricts provider sources; see [Compliance policy](../reference/compliance-policy.md). The job’s `workspace_path` is not restricted to `/workspaces` by the sidecar itself. Treat the sidecar as reachable only from the core and give it nothing more than the cloud identity it needs.

### Mapping (on by default)

The wizard’s repository step goes through the mapping sidecar, so users can type a repository name instead of a clone URL. The bundled service appends a bare name to `MAPPING_PREFIX_IDENTIFIER` with a `.git` suffix (`foo` → `https://github.com/MySuperOrg/foo.git`) and passes full `https://` URLs through; set the prefix to your organization’s base URL, or leave it empty to accept full URLs only. See [The bundled implementation](../reference/api/mapping.md#bundled).

To resolve business identifiers against a catalog (CMDB, Backstage) instead, point `services.mapping.endpoint` at your own implementation of the contract and drop the bundled container. Once enabled, a slow or unreachable mapper makes the repository scan fail with `504`/`502`; set `services.mapping.enabled: false` to use what users type as the URL without any call. A session’s providers and scopes come from the root module and its [manifest](../reference/root-module-manifest.md), not from the mapper.

### Notifications (optional, recommended)

The bundled implementation posts to one Slack incoming webhook and is suitable for production once the webhook and token come from your secret store. The core emits `iac.compliance.failed`, `iac.impact.high`, `iac.apply.failure`, and `system.exception.failure`, plus user-originated support requests from the web application; the audience is the session owner (or caller) plus every user with panel role `editor` or higher. If your operational channel is not Slack (Teams, e-mail, PagerDuty, an ITSM tool), implement the contract in [`contracts/openapi/notifications.v1.yaml`](../reference/api/notifications.md). Delivery is best-effort: a failure is logged and never fails a session.

### Authorization (optional, bring your own)

Kumoss ships no PDP (policy decision point): the contract is an extension point for your organization’s access policy. Leave it disabled until you deploy your own AuthZEN-compliant PDP.

Understand what this integration is and is not:

- It is consulted on **every write route** — IaC generation, drift, import, apply, PR creation, and PR merge. The core sends an AuthZEN Access Evaluation request (`POST /access/v1/evaluation`) with the caller’s identity, the action, and one provider scope of the session’s root module — one request per scope, all of which must allow. On a first call it runs inside the session, after the `202` and before the manifest setup saves anything.
- It is **not** Kumoss’s own access control. Who can log in, which operations a user may run, and who can see or act on a session are decided by OIDC plus the operation and panel roles stored in the core database ([Administer users and locks](administer-users-and-locks.md)).
- While disabled, the core treats every operation as authorized without calling anything. Once enabled, an unreachable PDP produces a `502`/`504` error, not an allow — the core never fails open.

Implement the [AuthZEN contract](../reference/api/authz.md) against your entitlement source, point `services.authz.endpoint` at it, and enable it.

## Configuration checklist (`config.yaml`)

`config.yaml` is baked into the core image at build time, or mounted at the path in `KUMOSS_CONFIG`. It contains no secrets and can live in version control. Review every section; the [configuration reference](../reference/configuration.md) has the fields and a [production-shaped example](../reference/configuration.md#example-production).

| Section | Production requirement |
| --- | --- |
| `environment` | `production` (or `staging`). Decide before the first boot: it is the label every prompt fetch uses, and changing it later means the label of every prompt you edited has to be moved in Langfuse (seeded prompts carry all three labels). |
| `oidc` | `issuer_url` and `client_id` set; `audience` for Auth0 and Okta; `scope` when the default does not fit. |
| `admin` | `default_root_email` for identity providers that emit `email_verified`; otherwise plan the one-off SQL grant ([Grant the first administrator access](enable-authentication.md#bootstrap-admin)). |
| `services.iac` | Endpoint of your IaC sidecar, token variable name, `job_timeout` chosen for your largest plans. There is no `enabled` flag; the sidecar is always called. |
| `services.notifications`, `services.mapping`, `services.authz` | Enabled only with a production-grade implementation behind `endpoint`; each with its own token variable. |
| `orchestration` | Keep `enable_compliance_checker: true` and `block_on_high_impact: true` unless you have another approval gate; the code defaults are `false`. Review the iteration limits, which bound the cost of a runaway session. |
| `llm` | Two model strings (or `model_list` aliases) for the provider you contract with; `max_output_tokens` within the provider’s limits. |
| `paths` | `upload_folder` identical in the core and IaC containers. |
| `database`, `redis` | Variable names only; values are secrets. `redis.default_url` points at the Compose service name, so set `KUMOSS_REDIS_URL` when Redis lives elsewhere. |
| `telemetry` | `langfuse_url`: the Langfuse base URL the core calls, used both for OTLP export and for the prompt API. The project’s key pair goes in the env vars named by `public_key_env` and `secret_key_env` (`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`); unset, the core falls back to the bundled stack’s development keys, which any other Langfuse refuses at boot. |
| `http.cors_origins` | Your real origin, for example `https://kumoss.example.invalid`. |
| `storage` | Provider, artifacts bucket or container, the endpoint the core calls, and the **public** endpoint browsers reach. Also `terraform_state_bucket`: set to `kumoss-terraform-state` as shipped, which puts Kumoss in charge of state; set it to `""` to leave state to each repository’s own backend instead ([Configure state backends](configure-state-backends.md)). |
| `git` | Provider matching your repository host, author identity. |

Changing any of these means rebuilding the core image (or updating the mounted file) and restarting the core.
