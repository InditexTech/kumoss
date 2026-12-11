# Quickstart

Source: https://inditextech.github.io/kumoss/prerelease/main/quickstart/

In this quickstart, you install Kumoss on one machine with Docker Compose, using the bundled stack as shipped, and open the running web application. To see what a session looks like before you install anything, watch [Kumoss in action](see-it-in-action.md).

There are two ways to install, and both start the same stack:

- **With the CLI.** The `kumoss` CLI asks for your settings in a short wizard, writes the configuration files for you, and starts the stack.
- **Manually.** You clone the repository, write the configuration files yourself, and start the stack with `docker compose`.

> **Important**
> Both paths set up a **local, single-machine stack** for development
> and evaluation, with authentication off. For a shared or production
> instance, see [Deploy to production](guides/deploy-to-production.md).

> **Tip**
> Prefer Kubernetes? Each release also publishes a Helm chart,
> `oci://ghcr.io/inditextech/charts/kumoss`. To install it, or to try it on
> a local kind cluster, see [Deploy with Helm](guides/deploy-with-helm.md).

## Prerequisites

Before you begin, make sure you meet the [prerequisites](prerequisites.md). Both paths need Docker, Docker Compose v2 or newer, your LLM provider credentials, a Git token, and credentials for at least one cloud.

## Choose how to install

|   | With the CLI | Manually |
| --- | --- | --- |
| What you do | Run one install line, then answer the `kumoss init` wizard. | Clone the repository, copy and edit three `.env` files and `config.yaml`, then run `docker compose up`. |
| Where the files live | A managed home, `~/.kumoss` by default. | Your clone of the repository. |
| Applying a change later | `kumoss config <section>` writes the change and recreates the affected containers. | You edit the file, then restart or recreate the container yourself. |
| What it covers | The common local setup: the bundled RustFS storage, and one credential method per cloud. Anything else is edited by hand in the generated `config.yaml`. | Every option in `config.yaml` and the `.env` files. |
| RustFS web console | On, bound to `127.0.0.1:9001`. | Off. |
| Platforms | Linux, macOS, and Windows through WSL2, on amd64 or arm64. | Any machine that runs Docker Compose. |
| Best for | The fastest first run on a fresh machine. | Running your own code changes, options the wizard does not offer, or learning what every file does. |

Every file the CLI writes is plain text you can read, diff and review, so the manual steps below stay the reference for what each setting means.

## Install with the CLI

The [CLI quickstart](cli/quickstart.md) walks this path step by step, with a two-minute video of the whole run. In short:

```bash
curl -fsSL https://raw.githubusercontent.com/InditexTech/kumoss/main/install.sh | bash
kumoss doctor   # check Docker, Compose and the home before writing anything
kumoss init     # answer the wizard, then let it start the stack
kumoss status   # containers, plus live probes on the core and each sidecar
```

The wizard asks for the LLM, Git, storage, cloud, engine and notifications settings, writes the four `.env` files, `config.yaml` and a `compose.override.yml` into the managed home, and starts the stack. It does not ask about the Langfuse keys: Langfuse keeps the development key pair the bundled stack provisions.

Once `kumoss status` shows every service running and every probe `ok`, continue with [See it working](#see-it-working). For what each generated file holds, see [How the CLI works](cli/how-it-works.md); for every command and its options, see [CLI commands](reference/cli-commands.md).

## Install manually

### 1. Clone the repository and create the environment files

```bash
git clone https://github.com/InditexTech/kumoss.git
cd kumoss

cp core/env.sample core/.env
cp services/iac/env.sample services/iac/.env
cp services/mapping/env.sample services/mapping/.env
```

Each `env.sample` documents its own variables and is the source of truth for their names. Every `.env` file is gitignored; never commit one. `services/notifications/.env` is optional: create it only when you turn on Slack notifications.

**Optional: repository mapping.** By default, a request names its repository by its full `https://` URL. To let users type a bare name instead, set `MAPPING_PREFIX_IDENTIFIER` in `services/mapping/.env` to the base URL the name is appended to: with `https://github.com/my-org/`, `foo` resolves to `https://github.com/my-org/foo.git`. The mapping sidecar is already on in the shipped `config.yaml` (`services.mapping.enabled`), and full `https://` URLs keep working with a prefix set.

### 2. Write `config.yaml`

`config.yaml` at the repository root is the single configuration file. Compose mounts it into the core container, and the core reads it at startup, so every edit needs `docker compose restart core`.

#### What to edit and what to keep

- **Set:** - `llm.model`: the model string of your main LLM. - `llm.small_model`: the model string of your lightweight LLM. The values below are only an example; replace both with the models you prefer. Model strings per provider: [LLM providers and models](reference/llm-providers.md). ```yaml llm: model: "vertex_ai/claude-sonnet-5-5" small_model: "vertex_ai/gemini-3.8-flash" ```
- **Change only if needed:** - `git.provider`: change it only for GitLab (`"GITLAB"`) or Azure DevOps (`"AZURE_DEVOPS"`). Default: `"GITHUB"`. Accepted values and supported hosts: [`git` configuration](reference/configuration.md#config-git). ```yaml git: provider: "GITHUB" # or "AZURE_DEVOPS", "GITLAB" ```
- **Keep as shipped:** - Every other field. A field you leave out falls back to the core’s built-in default.

### 3. Fill in `core/.env`

`core/.env` holds the core’s runtime secrets, such as the LLM API keys and the Git token. The core does not start without them.

> **Warning**
> Every `.env` file is gitignored. Never commit one that contains
> real credentials.

#### What to edit and what to keep

- **Set:** - **LLM provider credentials:** the API key or authentication variables LiteLLM needs for the provider prefixes in `llm.model` and `llm.small_model`. See the examples below, and [provider credential variables](reference/llm-providers.md#provider-credentials) for every provider. - `GIT_USER`, `GIT_TOKEN`: the username and personal access token of an account on the provider named by `git.provider`.
- **Keep as shipped:** - Every other value in `core/env.sample`: the internal tokens, container URLs, and service connection details already match the bundled Compose stack. For every variable, see [Environment variables and secrets](reference/environment-variables.md).

> **Tip**
> After the stack is running, apply a change to `core/.env` by
> recreating the container with `docker compose up -d core`.
> `docker compose restart` does not reload `.env` files.

#### Examples

Anthropic

```env
ANTHROPIC_API_KEY="sk-ant-xxxxxxxxxxxxxxxxxxxxxxxx"
```

Google Vertex AI

```env
VERTEXAI_PROJECT="your-gcp-project-id"
VERTEXAI_LOCATION="us-central1"
VERTEXAI_CREDENTIALS='{"type": "service_account", "project_id": "my-project", ...}'
```

Azure OpenAI

```env
AZURE_API_KEY="xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
AZURE_API_BASE="https://your-resource.openai.azure.com"
AZURE_API_VERSION="2025-01-01-preview"
```

Git credentials

```env
GIT_USER="your-git-username"
GIT_TOKEN="ghp_xxxxxxxxxxxxxxxxxxxxxxxx"
```

### 4. Fill in `services/iac/.env`

`services/iac/.env` passes your cloud credentials and the IaC engine choice to the IaC sidecar.

> **Note**
> Missing or invalid cloud credentials do not stop the container. The
> engine runs anyway, and the authentication error appears in the session as a
> failed `init`, `plan`, or `apply`.

#### What to edit and what to keep

- **Set:** - **Cloud provider credentials:** the authentication variables your OpenTofu or Terraform providers read. See [Terraform providers](reference/terraform-providers.md) for the minimum set per cloud and authentication method.
- **Change only if needed:** - `IAC_BINARY`: the sidecar runs OpenTofu 1.12.6 by default. Set `IAC_BINARY=terraform` only to use the bundled HashiCorp Terraform 1.16.0 instead; selecting Terraform makes your use subject to its BUSL-1.1 license.
- **Keep as shipped:** - The internal service settings, such as `KUMOSS_IAC_TOKEN`: they must match `core/.env`.

> **Tip**
> After changing `services/iac/.env`, recreate the sidecar with
> `docker compose up -d iac`.

#### Examples

AWS

```env
AWS_ACCESS_KEY_ID="AKIAXXXXXXXXXXXXXXXX"
AWS_SECRET_ACCESS_KEY="xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
AWS_REGION="us-east-1"
```

Google Cloud

```env
GOOGLE_CREDENTIALS='{"type": "service_account", "project_id": "my-project", ...}'
```

Azure

```env
ARM_CLIENT_ID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
ARM_CLIENT_SECRET="xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
ARM_TENANT_ID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
```

### 5. Start Kumoss

```bash
docker compose up
```

Add `-d` to run in the background. Compose pulls the Kumoss images for the checked-out release from `ghcr.io/inditextech/kumoss-*` (`linux/amd64` and `linux/arm64`). To run code changes from your checkout instead, add `--build`; the first build downloads the base images, installs the Python dependencies, downloads both IaC engines, and compiles the web application.

After a later change to `config.yaml`, restart the core:

```bash
docker compose restart core
```

A change to a `.env` file needs the affected container recreated (`docker compose up -d core`, `docker compose up -d iac`); `docker compose restart` does not reload it.

### 6. Verify the services

```bash
docker compose ps
docker compose logs -f core
```

Wait for `Application startup complete` in the core log. Boot is strict: if a start-up step fails, the container exits with the reason in the log. A `notifications` container that has exited is expected while that optional sidecar is unconfigured.

```bash
curl http://localhost/api/v1/auth/config
```

With authentication disabled this returns a JSON document with an empty `issuer_url`.

## Where Terraform state lives

By default, Kumoss keeps Terraform state in the bundled RustFS object storage, in the `kumoss-terraform-state` bucket. Each project (repository and root-module path) gets its own state file, which starts **empty** the first time Kumoss works on it. Any `backend` block in the repository is ignored.

To use your own external state instead, new or already existing, in AWS S3, Azure Storage, or Google Cloud Storage, see [Configure state backends](guides/configure-state-backends.md).

## See it working

| URL | What it serves |
| --- | --- |
| `http://localhost` | Kumoss web application and the API under `/api/v1/…​` |
| `http://localhost:3000` | Langfuse: traces of every run and the prompt registry |

Port 80 serves the unauthenticated Kumoss application by default, port 9000 exposes presigned artifact downloads, and port 3000 serves Langfuse, on every interface of the host. Keep the stack on a machine only you can reach. The RustFS web console depends on the path you took: the CLI turns it on at `http://localhost:9001/rustfs/console/`, bound to loopback; a manual install leaves it off, and [RustFS console](guides/production/operations.md#rustfs-console) explains how to enable it.

> **Warning**
> Use a **test repository and a sandbox cloud scope** for this first
> run. Because every project starts with
> [empty state](#default-state), a repository whose infrastructure already
> exists gets a plan that creates it all again.

Open `http://localhost`. With authentication disabled you land directly in the wizard as the local developer. Enter a repository your Git token can push to, pick the root module, describe the infrastructure you need, answer the module’s scopes and variables if Kumoss asks for them, and follow the session. What each mode does is explained in [Guides](guides-overview.md); your sessions and the admin panel are described in [Administer users and locks](guides/administer-users-and-locks.md).

Open `http://localhost:3000` and sign in as `admin@example.com` with the password `kumoss-admin-1` (the development defaults the stack provisions) to see the run under **Sessions** and **Tracing**, and the seeded prompts under **Prompts**. Langfuse receives prompts, plans, and generated code in clear text; change those defaults before anyone else can reach the machine. See [Monitor with Langfuse](guides/monitor-with-langfuse.md).

## Stop or reset the stack

- Installed with the CLI
- Installed manually

```bash
kumoss run         # start the stack again later
kumoss uninstall   # stop, delete all volumes and the managed home
```

The CLI has no stop-only command. To stop the containers and keep your data, stop the CLI’s Compose project:

```bash
docker compose -p kumoss down
```

```bash
docker compose down            # stop; named volumes are kept
docker compose down -v         # stop and delete all volumes
```

Stopping keeps the databases, artifacts, and workspaces, so sessions and prompts survive a restart.

**`kumoss uninstall` and `docker compose down -v` delete the session database, the artifacts, the Langfuse traces and prompts, any in-progress workspaces, and the Terraform state** kept in RustFS.

## Next steps

- Installed manually? Skip the hand-written files on the next machine: [CLI quickstart](cli/quickstart.md).
- Hand the [Make a request](guides/make-a-request.md) and [FAQ](faq.md) to the people who will make requests.
- Review and adapt the seeded prompts; they encode a generic policy, not yours: [Customize prompts](guides/customize-prompts.md).
- Try a real login flow with your identity provider: [Enable authentication](guides/enable-authentication.md).
- Learn the role model and the admin panel: [Administer users and locks](guides/administer-users-and-locks.md).
- Decide where Terraform state should live before you point Kumoss at anything real: [Configure state backends](guides/configure-state-backends.md).
- Turn on the optional sidecars — Slack notifications, external authorization (it needs an implementation you provide) — from [`services`](reference/configuration.md#config-services) and [Environment variables and secrets](reference/environment-variables.md).
- Before sharing the instance with anyone, switch to the production deployment model: [Deploy to production](guides/deploy-to-production.md). On Kubernetes, the Helm chart does most of the work: [Deploy with Helm](guides/deploy-with-helm.md).

## Troubleshooting

Installed with the CLI? Run `kumoss doctor` first, then see [the CLI troubleshooting steps](cli/how-it-works.md#troubleshooting). The items below apply to both paths; where they name a file, a CLI install keeps the `.env` files under `~/.kumoss/src/` and `config.yaml` under `~/.kumoss/config/`, and `kumoss config` recreates the affected containers for you.

- **The core exits during boot.** Boot is strict and the reason is in `docker compose logs core` — most often missing LLM credentials, an empty `KUMOSS_IAC_TOKEN` or database URL in `core/.env`, or a Langfuse key pair (`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`) that does not match the one the stack provisions. Apart from the Langfuse services the stack has no healthchecks, so a dependency that was simply slower to start leaves the core stopped rather than retrying: run `docker compose up -d core` again.
- **Every session fails at validation with a `401` from the IaC sidecar.** `KUMOSS_IAC_TOKEN` differs between `core/.env` and `services/iac/.env`.
- **A `config.yaml` change has no effect.** Restart the core with `docker compose restart core`; the file is read only at startup. With the CLI, `kumoss config` recreates the affected containers for you.
- **`plan` or `apply` fails with a provider authentication error.** The cloud credentials in `services/iac/.env` are absent, invalid, or insufficient.
- **`plan` fails with `permission denied` on a file in the workspace.** The `workspaces` volume predates the current non-root containers. Run `docker compose down`, then `docker run --rm -v kumoss_workspaces:/workspaces alpine chown -R 10001:10001 /workspaces`, and start again.
- **`init` fails on the state backend, or every plan wants to recreate existing resources.** [Troubleshooting state backends](guides/configure-state-backends.md#state-troubleshooting).
- **Push or pull-request creation fails.** Check `GIT_USER`, `GIT_TOKEN`, that `git.provider` matches the repository host, and the token’s permissions.
- **A session aborts because a prompt is missing.** The prompt is absent from Langfuse or has no version labeled with the `environment` value. See [A session stops without an error](guides/customize-prompts.md#session-stops).
- **The browser cannot download an artifact.** Port 9000 must be reachable from the browser under the host in `storage.public_endpoint_url`.
- **LLM calls fail although the core booted.** Not every provider can be validated at boot. See [LiteLLM troubleshooting](reference/llm-providers.md#llm-troubleshooting).
