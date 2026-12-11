# CLI commands

Source: https://inditextech.github.io/kumoss/prerelease/main/reference/cli-commands/

This page lists every command of the `kumoss` CLI, the environment variables the installer and the CLI read, and the `config.yaml` keys the CLI writes. For a first install, follow the [CLI quickstart](../cli/quickstart.md); for why the CLI behaves the way it does, see [How the CLI works](../cli/how-it-works.md).

> **Important**
> The `kumoss` CLI is for **local development only**. It starts the
> bundled single-machine Compose stack and is not intended for production use.

Every command acts on one managed home, `~/.kumoss` by default. No command takes a `--home` flag; set `KUMOSS_HOME` to use another directory, as described in [Environment variables](#environment-variables).

## The installer

Downloads the release archive for this OS and architecture, verifies its SHA-256 checksum, and places the `kumoss` binary in the install directory. It never uses `sudo`. Re-running it replaces the binary, which makes it the upgrade and the downgrade path; it never touches an existing stack.

Supports Linux, macOS, and Windows through WSL2, on amd64 or arm64. Needs `curl` or `wget`, and `sha256sum` or `shasum`.

**Usage:**

```bash
curl -fsSL https://raw.githubusercontent.com/InditexTech/kumoss/main/install.sh | bash
```

**Options** are environment variables, set on the `bash` side of the pipe:

- `KUMOSS_VERSION` — the release to install, with or without the leading `v`. Default: the latest release. Releases before 1.1.0 do not include the CLI.
- `KUMOSS_INSTALL_DIR` — where the binary goes. Default: `~/.local/bin`.
- `KUMOSS_RELEASE_BASE` — the base URL releases are downloaded from, for a mirror. Default: the repository’s GitHub releases.

**Example:**

```bash
curl -fsSL https://raw.githubusercontent.com/InditexTech/kumoss/main/install.sh | KUMOSS_VERSION=1.2.3 bash
```

## kumoss init

Installs or reconfigures the stack. It creates the managed home, downloads `docker-compose.yml` at the CLI’s release tag, runs the wizard, writes `kumoss.yaml`, `config/config.yaml`, `compose.override.yml`, and the `.env` files, then offers to pull the images and start the stack in the background.

On an existing install, it first offers two choices:

- **Reconfigure** opens every form on the installed values, credentials included, and reuses the bearer tokens.
- **Keep** writes nothing, then offers to start the stack.

**Usage:** `kumoss init [--dry-run] [--foreground] [--certs]`

**Options:**

- `--dry-run` — asks every question but writes nothing: no directory, no file, no container. Prints the files a real run would write instead. The output contains real generated tokens, so treat it as a secret.
- `--foreground` — streams the stack’s logs instead of detaching. Ctrl-C stops the stack.
- `--certs` — trusts this host’s CA roots inside the `core` and `searxng` containers, for a machine behind a TLS-inspecting proxy such as a company VPN. `--host-certs` is accepted as an alias.

**Wizard keys:** the questions behave as one long form.

| Key | What it does |
| --- | --- |
| `shift+tab` | Back one field. On the first field of a form, opens the previous form. |
| `esc`, `ctrl+b` | Back a whole form, from any field. Where a list supports `/` filtering, `esc` first clears the open filter. |
| `enter`, `tab` | Forward. |

Going back keeps your answers. Changing an answer that decides what comes next, such as the LLM providers or the target clouds, rebuilds the questions after it. Inside a text box, `ctrl+b` no longer moves the cursor left; use `left`.

**Example:**

```bash
kumoss init --dry-run > /tmp/kumoss-preview.txt   # review, then delete it
kumoss init
```

## kumoss run

Starts a stack that is already configured, and writes nothing. It first runs the preflight checks (see [kumoss doctor](#doctor)): every answer in `kumoss.yaml` must match `config/config.yaml` and the `.env` files, and the credentials the configured LLM provider and clouds need must be filled in. If a check fails, it prints the problem with the command that fixes it, and starts nothing.

With no containers yet, it pulls the images first. With containers already there, it skips the pull and recreates the whole stack if any generated file is newer than the container that mounts it.

**Usage:** `kumoss run [--foreground]`

**Options:**

- `--foreground` — streams the stack’s logs instead of detaching. Ctrl-C stops the stack.

**Example:**

```bash
kumoss run
```

## kumoss config

Reopens one wizard section, prefilled from the installed files, and applies it. It shows a diff of the generated files with the secrets masked, asks for confirmation, then writes the files and recreates only the containers that read them. A stopped stack stays stopped; `kumoss run` picks up the new files. It needs no network access.

**Usage:** `kumoss config [<section>]`

With no section, it lists the sections and the containers each one recreates:

| Section | Recreates | Changes |
| --- | --- | --- |
| `llm` | `core` | The LLM providers, their credentials, and the model strings. |
| `git` | `core` | The Git provider, username, and token. |
| `cloud` | `iac` | The target clouds and their credentials. |
| `engine` | `iac` | OpenTofu or Terraform. |
| `storage` | `core`, `iac`, `object-storage` | The object storage settings. Changing the state backend does not migrate existing state. |
| `notifications` | `core`, `notifications` | The Slack sidecar and its webhook. |
| `secrets` | `core`, `iac`, `notifications`, `mapping` | Regenerates the three sidecar bearer tokens, on both sides of each pair. The only command that rotates them. |

When a section changes a container definition, such as a credential file mount or the engine binary, the recreate widens to `core`, `iac`, and `notifications`.

**Example:**

```bash
kumoss config llm
```

## kumoss status

Shows the running stack on one screen:

- the `docker compose ps` table: state, uptime, and restart count. A `/healthy` suffix appears only on services that define a Compose healthcheck;
- live probes: `/api/v1/auth/config` on the core, then each running sidecar’s own health endpoint;
- the Kumoss tag the stack was built from, and the optional pieces `init` left unset;
- pending recreates: containers older than a generated file they mount.

**Usage:** `kumoss status`

**Example output:**

```text
Kumoss 1.2.0 (stack main)

SERVICE        STATE              UPTIME        RESTARTS
core           running            Up 2 minutes  0
core-db        running            Up 2 minutes  0
iac            running            Up 2 minutes  0
langfuse-web   running/healthy    Up 2 minutes  0
...

core  http://localhost:80/api/v1/auth/config  ok
iac   http://localhost:80/iac/healthz         ok
```

## kumoss doctor

Checks what the stack needs from the machine, then the generated files. It only reads: it creates nothing, not even a missing home directory. Every check is printed, so one failure never hides the rest, and the command exits non-zero if any check fails.

| Check | Passes when |
| --- | --- |
| `docker` | The binary is on `PATH`. |
| `docker compose` | Compose is v2 or newer. |
| `docker daemon` | The Docker engine answers. |
| `home` | The home directory is writable, judged from its permission bits. A read-only mount or a denying ACL is only found by `init`. |
| `generated files` | The same preflight `kumoss run` makes. Skipped when there is no install yet. |

**Usage:** `kumoss doctor`

**Example output:**

```text
Kumoss 1.2.0 (stack main)

ok   docker           /usr/bin/docker (Docker version 27.1.1, build abc)
ok   docker compose   2.29.1
ok   docker daemon    server 27.1.1
ok   home             /home/me/.kumoss does not exist yet; init will create it

No /home/me/.kumoss/kumoss.yaml yet. Run kumoss init.
```

## kumoss logs

Shows the stack’s logs, through `docker compose logs`. With no service, it shows every container.

**Usage:** `kumoss logs [<service>…] [-f] [--since <duration>]`

**Options:**

- `-f`, `--follow` — follows the log output.
- `--since` — shows only logs since a time: a duration such as `30m` or `2h`, or a timestamp. Default: all logs.

**Example:**

```bash
kumoss logs -f --since 10m core iac
```

## kumoss home

Prints the managed home directory, taken from the first of: `KUMOSS_HOME`, the pointer file an earlier release that accepted a `--home` wrote, then `~/.kumoss`. `kumoss uninstall` clears the pointer.

**Usage:** `kumoss home`

**Example output:**

```text
Kumoss home is set to: /home/me/.kumoss
```

## kumoss uninstall

Stops the stack with `docker compose down -v`, which deletes every data volume, then removes the managed home. The binary and the pulled images stay.

> **Warning**
> The deleted volumes include the session database, the Langfuse
> traces and prompts, the workspaces, and any Terraform state kept in the
> bundled RustFS.

**Usage:** `kumoss uninstall [--purge]`

**Options:**

- `--purge` — skips the confirmation.

**Example:**

```bash
kumoss uninstall
```

## kumoss version

Prints the CLI version and the stack tag it targets. The tag is the release version for a release build, otherwise `KUMOSS_TAG`, otherwise `main`. A build from source reports the version `dev`.

**Usage:** `kumoss version`

**Example output:**

```text
kumoss 1.2.0 (stack v1.2.0)
```

## kumoss help

Describes a command, or lists them all.

**Usage:** `kumoss help [<command>] [--all]`

**Options:**

- `--all` — lists every command’s flags, grouped by command.

## kumoss self-install

Downloads and runs the current installer, which upgrades the binary in place with the same checksum verification, without pasting the `curl | bash` line again. The script is piped to `bash` and never written to disk. Needs `curl` or `wget` on `PATH`. Not supported on native Windows; use WSL2.

**Usage:** `kumoss self-install`

## Environment variables

| Variable | Read by | Effect |
| --- | --- | --- |
| `KUMOSS_HOME` | Every command | The managed home directory, instead of `~/.kumoss`. |
| `KUMOSS_TAG` | `init`, `status`, `doctor`, `version` | The stack tag a non-release build targets: `init` downloads `docker-compose.yml` at it. Ignored by release builds. |
| `KUMOSS_VERSION` | The installer | The release to install. |
| `KUMOSS_INSTALL_DIR` | The installer | Where the binary goes. |
| `KUMOSS_RELEASE_BASE` | The installer | The base URL releases are downloaded from. |

## config.yaml keys the CLI owns

The generated `~/.kumoss/config/config.yaml` starts from the repository’s
`config.yaml` and the CLI overlays only the keys below. Every other key keeps
the value the repository ships, and is yours to edit by hand: authentication
(oidc., `admin.`), `llm.model_list`, the authorization sidecar, the
storage timeouts, and the rest.

The CLI owns a key only when `kumoss.yaml` records an answer for it. While it owns a key, `kumoss run` and `kumoss doctor` compare the file against `kumoss.yaml`, and a hand edit stops `kumoss run` until the two agree again. Change an owned key with the `kumoss config` section in the table.

| Key | Section | Notes |
| --- | --- | --- |
| `llm.model`, `llm.small_model` | `llm` | Always asked. |
| `llm.temperature` | `llm` | Owned only once the LLM settings form has been answered. |
| `git.provider` | `git` | Always asked. |
| `storage.provider`, `storage.bucket`, `storage.terraform_state_bucket`, `storage.region`, `storage.endpoint_url`, `storage.public_endpoint_url` | `storage` | Set to the bundled RustFS values. The wizard does not offer other storage models yet. |
| `services.notifications.enabled` | `notifications` | Always written. |
| `services.mapping.enabled` | See below | Always written. The wizard does not ask it; a first install turns it off. |

### Turn on repository mapping

The `mapping` section of `kumoss config` is not available yet, so a mapping change goes through the files and a reconfigure:

1. Set `services.mapping.enabled: true` in `~/.kumoss/config/config.yaml`.
2. Set `MAPPING_PREFIX_IDENTIFIER` in `~/.kumoss/src/services/mapping/.env`, for example `https://github.com/my-org/`.
3. Run `kumoss init` and choose **reconfigure**. It reads the setting back from `config.yaml` into `kumoss.yaml`, so the two agree.

Until the reconfigure, `kumoss run` reports the mismatch and suggests `kumoss config mapping`, which answers `unknown section`.

## Errors

| Message | Cause and action |
| --- | --- |
| A preflight problem from `kumoss run` or `kumoss doctor` | A file no longer matches `kumoss.yaml`, or a required credential is blank. Each problem names the `kumoss config <section>` that rewrites it. |
| `unknown section "<name>"` | `kumoss config` was given a section that is not in its list. Run `kumoss config` with no section to see them. |
| `unknown flag: --home` | No command takes `--home`. Set `KUMOSS_HOME` instead. |
| `self-install is not supported on native Windows; use WSL2` | Run the CLI inside WSL2. |
| `unsupported OS` or `unsupported architecture`, from the installer | The installer supports Linux, macOS, and WSL2, on amd64 or arm64. |
