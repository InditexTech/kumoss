<!--
SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)

SPDX-License-Identifier: Apache-2.0
-->

# CLI demo recordings

[VHS](https://github.com/charmbracelet/vhs) tapes for the README and the docs:

| Tape             | Shows                                                                 |
| ---------------- | --------------------------------------------------------------------- |
| `status.tape`    | `kumoss status`, then `kumoss status --json`                          |
| `init.tape`      | `kumoss init --dry-run`: section header, review screen, file preview  |
| `dashboard.tape` | the dashboard: status, a confirmed stop, logs with a filter, doctor, config, help |

The recordings never touch a real Docker daemon. The image built from
`Dockerfile` puts `fake-docker` on the `PATH` as `docker`. That script returns
fixed output for the compose subcommands the CLI runs, and keeps its state in
`$FAKE_DOCKER_STATE`.

## Recording

From `client/cli`:

```sh
# A static binary the VHS image can run; demo/bin is gitignored.
docker run --rm -v "$PWD":/app -w /app -e CGO_ENABLED=0 golang:1.27 \
  go build -o demo/bin/kumoss .

docker build -t kumoss-cli-vhs demo/

for tape in status init dashboard; do
  docker run --rm -v "$PWD":/vhs -w /vhs --user "$(id -u):$(id -g)" -e HOME=/tmp \
    kumoss-cli-vhs "demo/$tape.tape"
done
```

Each tape writes `demo/<tape>.gif`.

- Tape paths are relative to `client/cli`, which is mounted at `/vhs`.
- `init.tape` and `dashboard.tape` download from GitHub: the env samples, and
  for the dashboard's off-camera install the stack's `config.yaml`. Behind a TLS-inspecting proxy,
  add `-v /etc/ssl/certs/ca-certificates.crt:/etc/ssl/certs/ca-certificates.crt:ro`,
  or the downloads fail.
- The tapes set `KUMOSS_THEME=dark` and `COLORTERM=truecolor`. Without
  `COLORTERM`, VHS gets the 256-colour fallback of the palette.
