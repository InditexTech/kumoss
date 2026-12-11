# CLI quickstart

Source: https://inditextech.github.io/kumoss/prerelease/main/cli/quickstart/

> **Important**
> The `kumoss` CLI is for **local development only**. It starts the
> bundled single-machine Compose stack and is not intended for production use.
> For a deployment, see
> [Deploy to production](../guides/deploy-to-production.md) and
> [Deploy with Helm](../guides/deploy-with-helm.md).

The `kumoss` CLI writes the files the manual setup asks you to write by hand - the four `.env` files, `config.yaml`, and the Compose override - from a short wizard, then starts the stack. This page goes from an empty machine to the running web application. For what the wizard does behind the scenes, see [How the CLI works](how-it-works.md).

> **Tip**
> This is one of the two install paths. To compare it with writing the
> files by hand, see [Choose how to install](../quickstart.md#choose);
> the manual steps stay supported and are the reference for every setting.

## Watch the whole run

The video below follows this page from the install line to a cleaned-up machine in two minutes: install, configure with the wizard, start the stack, make a first request in the browser, check the stack in Langfuse and from the terminal, and uninstall.

Your browser does not support the video tag.

About this recording

- **The terminal is a real run**, from `kumoss init` onward. The wizard and the image pulls are sped up; the real first start took about five minutes.
- **The install step is recreated.** The recording starts at `kumoss init`, so the `curl … | bash` line and its output are drawn from the strings `install.sh` prints.
- **The first request is a demo.** The IP address and the repository it names are examples, not real infrastructure.
- **Every credential is a placeholder**, the username is anonymized, and the Langfuse trace contents are blurred. The `.env` files are never shown, because they hold the generated bearer tokens.

## Prerequisites

The CLI needs what the stack needs: a machine with Docker, Docker Compose v2 or newer, and the model credentials your deployment will use. See [prerequisites](../prerequisites.md).

`kumoss doctor` checks the machine for you before anything is installed; run it if a step below fails.

## Step by step

### 1. Install the CLI

```bash
curl -fsSL https://raw.githubusercontent.com/InditexTech/kumoss/main/install.sh | bash
```

The script detects the OS and architecture, downloads the release archive, and **verifies its SHA-256 before unpacking**. It never uses `sudo` and never writes outside your home. The binary lands in `~/.local/bin`.

With no `KUMOSS_VERSION` set, it installs the latest release. To pin a specific one - for a script, a shared machine, or a rollback - set the version in the environment; the `v` is optional. The variable must reach `bash`, not `curl`, so it goes on the right of the pipe:

```bash
curl -fsSL https://raw.githubusercontent.com/InditexTech/kumoss/main/install.sh | KUMOSS_VERSION=1.2.3 bash
```

Re-running the script replaces the binary, so the same line is the upgrade and the downgrade; it never touches an existing stack. Once the CLI is installed, `kumoss self-install` downloads and runs the same script for you.

The script supports Linux, macOS and Windows through WSL2, on amd64 or arm64.

> **Note**
> The CLI ships in the 1.1.0 release. Earlier tags predate it, so pinning
> anything below that leaves you without a `kumoss` binary.

If `~/.local/bin` is not on your `PATH`, add it or copy the binary somewhere that is:

```bash
export PATH="$HOME/.local/bin:$PATH"
kumoss version
```

### 2. Check the machine

```bash
kumoss doctor
```

```bash
Kumoss 1.2.0 (stack main)

ok   docker           /usr/bin/docker (Docker version 27.1.1, build abc)
ok   docker compose   2.29.1
ok   docker daemon    server 27.1.1
ok   home             /home/me/.kumoss does not exist yet; init will create it

No /home/me/.kumoss/kumoss.yaml yet. Run kumoss init.
```

The version, paths and Docker versions above are illustrative; yours will differ. Every line must read `ok`. A `FAIL` names what to fix; `doctor` only reads, so running it costs nothing.

### 3. Run the wizard

```bash
kumoss init
```

The wizard asks, in order:

1. **LLM** - one provider, or two to use a different vendor for the complex and the lightweight model, with each provider’s credentials, its model strings and the sampling temperature. The form starts from what `config.yaml` already holds. The completion cap and the per-call timeout are not asked for: `llm.max_output_tokens` and `llm.timeout` keep the file’s values.
2. **Git** - the host, the username and the token used for pull requests. The commit author is not asked for: `config.yaml` already names it, and the wizard leaves that value alone.
3. **Storage** - the bundled RustFS. Nothing to answer: its addresses, its buckets and its web console are all set to the values the bundled stack starts with. The other storage models (an external S3-compatible store and an Azure Storage Account) are not offered by the wizard yet.
4. **Cloud** - the clouds the IaC engine will target, with credentials. At least one cloud is required. Each cloud is asked for the one method that works inside the Compose stack: AWS static access keys and a region, an Azure service principal, a Google Cloud service-account key, an OCI config file, a kubeconfig. AWS named profiles are not offered yet. The Google Cloud credential is asked over two screens, the method and then the one field it needs: the service-account JSON pasted inline, which is written to `services/iac/.env` as `GOOGLE_CREDENTIALS` and needs no file, or the path of a key file, which is bind-mounted read-only into the `iac` container with `GOOGLE_APPLICATION_CREDENTIALS` pointing at it. A path may use `~` or `$HOME` and is stored resolved; the wizard refuses one with no file behind it, and one the `iac` container could not read, since it runs as uid `10001`.
5. **Engine** - OpenTofu (the default) or Terraform.
6. **Notifications** - whether to enable the Slack sidecar, and its webhook.

Then it offers to pull the images and start the stack.

What the wizard does not ask about, and what stands instead:

- the **completion cap and the call timeout** keep what `config.yaml` says — `llm.max_output_tokens` and `llm.timeout`, tuned there rather than asked about;
- the **RustFS console** is on, reachable at [http://localhost:9001/rustfs/console/](http://localhost:9001/rustfs/console/) and bound to loopback, with the keys the container itself defaults to;
- the **Langfuse keys** stay the development pair the bundled stack provisions. Langfuse creates a project’s keys on its first start only, so a different pair is copied from its UI and set in `core/.env` by hand.

A request names its repository by its full `https://` URL.

> **Note**
> Re-running `kumoss init` on an existing install offers **reconfigure** or **keep**. Keep writes nothing at all, so it is safe to answer when you only wanted to see the options. A reconfigure opens every form on what is installed, credentials included, and reuses the bearer tokens; `kumoss config secrets` is the only command that regenerates one.

### 4. Watch it come up

```bash
kumoss status
```

```bash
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

The table is `docker compose ps`; a `/healthy` suffix appears only on the services that define a Compose healthcheck, the Langfuse ones. The lines under it are live probes, and the core probe is what proves the API answers, not merely that the container runs. As above, the version and the timings are illustrative.

### 5. Open the application

Browse to [http://localhost:80](http://localhost:80). With the default `config.yaml`, authentication is off and every request runs as a local development administrator; to turn it on, see [Enable authentication](../guides/enable-authentication.md).

The same stack also serves, on the host:

- [http://localhost:9000](http://localhost:9000) - the RustFS S3 API, through the proxy; presigned download links point here. An API, not a page to open: `kumoss init` does not print it.
- [http://localhost/langfuse](http://localhost/langfuse) - the Langfuse UI for LLM traces and prompts. The proxy redirects it to port 3000, which Langfuse needs because the stock image cannot serve under a path; the address above is the one to remember.
- [http://localhost:9001/rustfs/console/](http://localhost:9001/rustfs/console/) - the RustFS console. Bound to loopback, and you sign in with the container’s own keys, which `core/.env` and `src/object-storage.env` both carry.

`kumoss init` prints the addresses worth opening once the stack is up.

To make your first request, continue with [See it working](../quickstart.md#see-it-working) on the Quickstart page, which applies to both install paths.

## What just happened

`kumoss init` created a managed home, `~/.kumoss` by default:

```text
~/.kumoss/
├── kumoss.yaml            # your answers, secrets excluded (0600)
├── src/
│   ├── docker-compose.yml # downloaded at the CLI's release tag
│   ├── core/.env          # generated (0600)
│   ├── object-storage.env # generated, the console's own keys (0600)
│   └── services/
│       ├── iac/.env       # generated (0600)
│       ├── mapping/.env   # generated (0600)
│       └── notifications/.env
├── config/
│   ├── config.yaml        # generated, mounted into the core
│   └── config.yaml.example
└── compose.override.yml   # generated
```

Nothing here is hidden or compiled in: every file is plain text you can read, diff and review. See [How the CLI works](how-it-works.md) for what each one holds and why.

## Next steps

- Change one thing without redoing the wizard: `kumoss config llm`, `kumoss config cloud`, and the other sections.
- Start the stack again later: `kumoss run`.
- Follow the logs: `kumoss logs -f core`.
- Remove everything: `kumoss uninstall`, which stops the stack and deletes the managed home and its volumes.
- Look up any command’s options: [CLI commands](../reference/cli-commands.md).
