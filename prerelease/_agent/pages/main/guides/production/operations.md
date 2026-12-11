# Operations

Source: https://inditextech.github.io/kumoss/prerelease/main/guides/production/operations/

This is the last of four pages that expand [Deploy to production](../deploy-to-production.md): with networking and hardening decided, this page covers what each data service holds and how to run it in production, how to back up and upgrade a deployment, how to verify a fresh deployment, and how to diagnose the failures a production deployment is most likely to hit.

## Data services and persistence

**PostgreSQL (core).** The system of record: users and roles, sessions and their ownership, rounds, statuses, conversation history, pull requests, and artifact metadata. Use a managed instance with backups and TLS. The core migrates the schema with Alembic at start-up, in one transaction, so a failed migration leaves the database as it was and the core does not start. Back the database up before every upgrade: migrations are not undone automatically.

**Redis.** A cache; the database remains authoritative and cache operations fail open at runtime. The boot-time connectivity check must succeed, so Redis has to exist, but it needs no persistence.

**Object storage.** `storage.bucket` holds reports, plans, drift output, and code-change artifacts under `sessions/<session>/rounds/<round>/`. A second bucket, `storage.terraform_state_bucket`, holds Terraform/OpenTofu state under `<state_id>/terraform.tfstate` — it ships set to `kumoss-terraform-state`, so this is on by default; set it explicitly to `""` to leave state to each repository’s own backend instead. Every configured bucket is created at boot if missing, and the core **fails to boot** if the store is unusable. Choose `storage.provider`:

- `S3`: AWS S3 on its regional endpoint, credentials from the default chain or static keys. State uses the `s3` backend with `use_lockfile = true`.
- `STORAGE_ACCOUNT`: an Azure storage account with a shared key. State uses the `azurerm` backend with native blob leases.
- `RUSTFS`: RustFS or any S3-compatible server with a custom endpoint.

Browsers download artifacts through **presigned URLs** built against `storage.public_endpoint_url`, so that endpoint must be reachable from users' browsers over TLS, and the bucket policy must allow presigned reads. Links are valid for `storage.presign_expiry_seconds` (48 hours by default). Apply lifecycle and retention rules; Kumoss never deletes stored artifacts (it only removes an object whose database record failed to be written).

Since Kumoss-managed state is on by default, treat the **state bucket differently from the artifacts bucket**. It is never browser-facing and needs no presigned reads; it must be reachable from the **IaC sidecar**, not from users; and it should carry versioning and soft delete, be excluded from any artifact expiry rule, and be included in your restore drills — it is the record of what Kumoss has built. Kumoss never deletes a state object. Details and per-provider IAM minimums: [Operations](../state-backends/kumoss-managed.md#operations).

**Langfuse.** Required at core start-up (prompt seeding retries for about 90 seconds and then aborts the boot) and on every request (prompt fetch). Run it with its PostgreSQL, ClickHouse, Redis and bucket, back up the PostgreSQL database (prompts, users, API keys) and ClickHouse (traces), and keep the UI behind TLS and network controls: it holds prompts, plans, generated code, repository metadata, and user identifiers. Both the OTLP export and the prompt API authenticate with the project’s API key pair (`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`); the UI has its own login. The same `telemetry.langfuse_url` serves both trace export and the prompt API ([Configuration](../monitor-with-langfuse.md#configuration)).

**Checked-in defaults you must not carry into production.** The compose file hard-codes several credentials and settings that are fine only on an isolated workstation:

- `POSTGRES_PASSWORD=postgres` on `core-db` and `langfuse-db` (the latter overridable with `LANGFUSE_DB_PASSWORD`), and the matching password embedded in `KUMOSS_SQL_DATABASE_URL`. Replace them with generated passwords from your secret store, and update `KUMOSS_SQL_DATABASE_URL` to match.
- The Langfuse development defaults: the project key pair `pk-lf-kumoss-dev` / `sk-lf-kumoss-dev`, the admin login `admin@example.com` / `kumoss-admin-1`, and the `SALT`, `ENCRYPTION_KEY`, `NEXTAUTH_SECRET`, ClickHouse and Redis passwords. Each is overridable from the shell or a root `.env` (see the comments on `langfuse-web` in `docker-compose.yml`); keep the core’s `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` matching the project keys.
- `object-storage` sets no `RUSTFS_ACCESS_KEY` / `RUSTFS_SECRET_KEY`, so RustFS runs with its built-in `rustfsadmin` / `rustfsadmin` credentials. Before onboarding real data, set both on `object-storage` to generated values and set the same values in the core’s `RUSTFS_ACCESS_KEY`/`RUSTFS_SECRET_KEY`. Set them explicitly on both sides: when the variables are absent, RustFS and the core (with `storage.provider` set to `RUSTFS`) both silently fall back to `rustfsadmin`. Deleting them does not remove the default; only setting them does.
- Floating image tags (`rustfs/rustfs:latest`, `ghcr.io/astral-sh/uv:latest` in every Python Dockerfile, `node:24-alpine`, `postgres:17`, `redis:8.8`) are convenient for local use but not reproducible. Pin every image you run in production by digest.

**RustFS console.** The compose file ships the console off (`RUSTFS_CONSOLE_ENABLE=false` on `object-storage`): Kumoss only needs the S3 API on port 9000, and the nginx reference proxies nothing else.

The `kumoss` CLI offers to turn it on when you pick the bundled RustFS store, which is a workstation convenience and not a production setup. Answering yes writes an override that sets `RUSTFS_CONSOLE_ENABLE=true`, binds the console to `127.0.0.1:9001`, and hands `object-storage` a `src/object-storage.env` holding the access and secret keys you were asked for — the same pair it mirrors into `core/.env`, because the core signs presigned URLs with them and RustFS has to accept the signature. See [How the CLI works](../../cli/how-it-works.md).

Outside that, set the console up yourself by following the [RustFS console documentation](https://docs.rustfs.com/en/administration/console). With the bundled compose file that means:

- Set `RUSTFS_CONSOLE_ENABLE=true` on `object-storage`. The console listens on `RUSTFS_CONSOLE_ADDRESS`, `:9001` by default, and is served under `/rustfs/console/`.
- Make port 9001 reachable. Nothing publishes or proxies it today. For a workstation, bind it to loopback only: ```yaml object-storage: environment: - RUSTFS_CONSOLE_ENABLE=true ports: - "127.0.0.1:9001:9001" ``` Then open `http://localhost:9001/rustfs/console/` and sign in with the RustFS credentials: `rustfsadmin` / `rustfsadmin` unless you set `RUSTFS_ACCESS_KEY` / `RUSTFS_SECRET_KEY` on `object-storage`.
- Beyond a workstation, follow the RustFS recommendations: serve the console over TLS, restrict network access to its listener, rotate the `rustfsadmin` keys before anyone else can reach it, and use least-privilege accounts for routine work. Never put the console on the public presigned-URL endpoint (port 9000). The image also ships `RUSTFS_CONSOLE_CORS_ALLOWED_ORIGINS=*`, so scope that to your console’s origin if you use it cross-origin.

## Backups and upgrades

Back up: the core PostgreSQL database, the Langfuse PostgreSQL database (prompts) and ClickHouse (traces), the artifacts bucket, and — with the highest priority — wherever **Terraform state** lives, since losing it means losing the record of the infrastructure Kumoss manages. That is the state bucket if you enabled Kumoss-managed state, and otherwise the backend each repository declares, which is covered by whoever owns it. The workspace volume needs no backup beyond surviving restarts.

Upgrading Kumoss:

Back up the core database. The new core migrates it at start-up. The one exception is a volume that predates OIDC support, documented in full in [Data and state](../../architecture/data-and-state.md): the core refuses to start on it, so migrate or drop it by hand first.

Read [Upgrade notes](../upgrade-notes.md). Upgrading to
the release that reads providers from the root module needs two
actions: copy each project’s Kumoss-managed state to its new key
(the scope left the key), and upgrade any custom IaC, authorization
or mapping implementation to its 2.0.0 contract together with the
core. Prompts you curated under azure-, `gcp-` or vmware-
names must be copied to `azurerm-`, google- and `vsphere-`.

Rebuild or pull the images and the configuration for the new version.

On the next core start new prompt seed files are created in Langfuse, and changed seeds replace the versions the seeder pushed: every environment label on a prompt’s `seed` version moves to the new seed version. Labels you point at your own versions never move, so review the seed changes for those and apply the ones you want as new prompt versions.

Upgrading from a release that used Phoenix: export your prompts before upgrading and import them into Langfuse afterwards, as [Upgrade notes](../upgrade-notes.md) describes. Traces stay in Phoenix and are not migrated.

AWS deployments: the account is enforced by the provider, not by the iac service. Generated code passes `aws_account_id`, which the core sends as the AWS scope, to the provider’s `allowed_account_ids`, so a command whose credentials belong to another account fails (see [IaC service API](../../reference/api/iac.md#environment-and-input-variables)). Existing modules with a bare `provider "aws" {}` are not protected: they run in whatever account the iac service’s credentials belong to. Add `allowed_account_ids = [var.aws_account_id]` (and declare the variable) to them, or run one iac deployment per AWS account. Make sure every AWS scope is its 12-digit account ID.

Generated code changes shape (see [Terraform providers](../../reference/terraform-providers.md)):

- New workspaces get newer provider majors (for example `hashicorp/aws` `~> 6.0`, `hashicorp/azurerm` `~> 5.0`). Existing workspaces keep their pins and, on AWS, their provider `region`.
- AWS and OCI code now declares `aws_account_id` or `compartment_ocid` with no default. A repository pipeline that runs merged code outside Kumoss must set `TF_VAR_aws_account_id` or `TF_VAR_compartment_ocid`.

Do not change `environment` on an existing deployment without first tagging every prompt version with the new value.

## Verification checklist

After the first deployment:

```bash
# Public route: issuer must be non-empty in production
curl https://kumoss.example.invalid/api/v1/auth/config

# Protected route: must answer 401 without a token
curl -i https://kumoss.example.invalid/api/v1/users/me

# Sidecar liveness from inside the cluster network
curl http://iac:8082/healthz
```

Then, as the bootstrap administrator:

1. Sign in; confirm the user page shows the Admin section and the admin portal lists users.
2. Run a generate session against a test repository and a test cloud project; confirm the branch, the pull request, the report, and the traces in Langfuse, in the `production` environment with the `generate` tag. Also confirm state landed where you intended: with the shipped default (Kumoss-managed state), the core logs `Terraform state: <provider> bucket=<bucket> key=<state_id>/terraform.tfstate` before `init` and that object must exist in the state bucket afterwards; if you set `storage.terraform_state_bucket` to `""`, check the backend the repository declares instead, and confirm `init` did not silently fall back to local state. Either way the pull request must contain **no** `backend_override.tf` and no `*.tfstate`.
3. Trigger a compliance failure or a high-impact change and confirm the session is locked and the notification arrives.
4. Apply from a session that passed, and confirm the plan that ran is the one reviewed.
5. Restart the core and confirm it boots (prompt seeding reports `already present`) and that sessions resume normally.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| Core exits with `Services the core calls have no bearer token` | The IaC sidecar’s token variable, or that of a sidecar enabled in `config.yaml`, is empty in the core’s environment. | Set a distinct bearer token on both sides of every enabled sidecar. |
| Core exits with `Langfuse unreachable after 15 attempts` | Langfuse is not reachable at `telemetry.langfuse_url` from the core, or was still migrating its databases. | Fix the URL or the network path, then restart the core. |
| Core exits with `Langfuse refused the API key pair (401)` | `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` are unset (the core then uses the bundled stack’s development keys) or belong to another project. | Set the key pair of the Langfuse project, then restart the core. |
| Core exits with `telemetry.collector_url was the Phoenix URL` | `config.yaml` still carries the Phoenix setting. | Replace it with `telemetry.langfuse_url` ([Upgrade notes](../upgrade-notes.md)). |
| Core boots with every optional sidecar disabled although `config.yaml` enables them | `KUMOSS_CONFIG` points at a missing path or a directory; the core fell back to defaults (the IaC sidecar is always called regardless, and its own default endpoint is unlikely to resolve, which surfaces as a different failure). | Fix the mount path so `KUMOSS_CONFIG` resolves to a regular file. |
| Users get `401 Token validation failed …​ audience` | Usually the API scope or `audience` setting. | See [OIDC troubleshooting](../enable-authentication.md#troubleshooting). |
| The session view never updates | The ingress buffers the SSE path. | Disable buffering for `/api/v1/events/subscribe/`. |
| Artifact links fail in the browser | `storage.public_endpoint_url` is not reachable from browsers, or the presigned host differs from the endpoint users reach. | Point `storage.public_endpoint_url` at a browser-reachable address and restart the core with the updated configuration. |
| Every plan fails with `permission denied` on state or plan files | The shared workspace is not writable by uid `10001`, or the two containers run as different users. | `chown -R 10001:10001` the workspace volume and align `KUMOSS_UID`/ `KUMOSS_GID` on both images. |
| `init` fails downloading providers | Egress to `registry.opentofu.org` (or `registry.terraform.io`) is blocked or TLS-inspected. | Allow the egress, or mount your inspection CA into the IaC container. |
| Every session plans against empty state and nothing is recorded | This happens when a deployment has explicitly set `storage.terraform_state_bucket` to `""` and the target repository declares no backend of its own: `init` then falls back to local state, whose file dies with the workspace. | Add a backend to the repository, or remove the explicit `""` (a bucket name, or dropping the key, re-enables Kumoss-managed state) and restart the core with the updated configuration. |
| `init` fails with `InvalidAccessKeyId` after switching `storage.provider` to `S3` | `RUSTFS_ACCESS_KEY` and `RUSTFS_SECRET_KEY` are still set to `rustfsadmin`, so those keys were embedded into the state backend block. | Blank both and restart the core. |
| `init` fails on the state backend with `AccessDenied` or a credentials error | The **IaC sidecar** lacks credentials or permissions for the state bucket, or cannot reach `storage.endpoint_url`. Granting the role to the core alone is not enough. | See [Credentials required](../state-backends/kumoss-managed.md#credentials-required). |
| Every plan proposes creating resources that already exist | The project’s state key changed, or state was not migrated after a backend change; `init` always uses `-reconfigure` and never migrates. | See [Changing backend configuration](../configure-state-backends.md#changing-backend-configuration). |
| `Error acquiring the state lock` | Another run holds it, or a crashed run left it stale. | Clear it deliberately ([Locking](../state-backends/kumoss-managed.md#locking)). |
| `init` fails on a missing backend configuration file | `IAC_BACKEND_CONFIG` is not validated at startup, so the sidecar starts and the error appears in the first job that runs `init`. The file is not mounted at that path inside the container, or is not readable by uid `10001`. | Fix the mount and its ownership, or unset the variable. |
| A run stopped without a failure message | A prompt was missing in Langfuse for the deployment’s `environment` label. | See [A session stops without an error](../customize-prompts.md#session-stops). |
