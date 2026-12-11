# HTTP APIs

Source: https://inditextech.github.io/kumoss/prerelease/main/reference/api/

A Kumoss deployment has two kinds of HTTP surface, and they are documented from two different sources.

The **core API** is the browser-facing orchestration API. It is a FastAPI application whose routers live in `core/src/api/v1/`. There is no hand-written specification for it: the routers are the source of truth, and FastAPI derives the OpenAPI document from them at runtime. [Core API](core.md) documents every route it exposes.

The **sidecar contracts** are four hand-written OpenAPI 3.1 documents in `contracts/openapi/`. They define what the core expects of the authorization, IaC, mapping, and notifications services. Here the specification is the source of truth. Kumoss bundles services for IaC and notifications under `services/`, while mapping and authorization are optional extension points you implement yourself — the core calls every service through a generated client and never imports an implementation directly. Each sidecar page below documents its contract and, where Kumoss bundles one, the behavior of the bundled implementation.

[Core API](core.md)

Every route under `/api/v1`, grouped by router, with the role each one requires and the shape it returns.

[IaC sidecar API](iac.md)

The mandatory sidecar: one IaC engine command per asynchronous job, polled by the core. Environment and input variables, import discovery, and state backends.

[Notifications sidecar API](notifications.md)

Channel-agnostic notification dispatch. The bundled implementation posts to a Slack incoming webhook.

[Mapping sidecar API](mapping.md)

Resolves a business identifier into a repository URL, branch, and sub-path. No bundled implementation; while disabled the core answers with an identity passthrough.

[Authorization sidecar API](authz.md)

Per-resource cloud access decisions. Consulted from exactly one core route, and disabled by default. No bundled implementation.

## Where the core API lives

The core mounts every router under `/v1` and runs with `root_path="/api"`, so the reverse proxy publishes the routes as `/api/v1/…​`. Every path in this reference is written with that prefix, because it is the path a browser or an external client uses. Inside the container the same route answers at `/v1/…​`.

FastAPI’s own interactive documentation is generated from the same routers and is reachable at `/api/docs` on a running deployment, with the raw OpenAPI document at `/api/openapi.json`.

## Where the sidecar contracts live

`contracts/` is the source of truth for what every Kumoss service — including third-party and enterprise implementations — must satisfy:

- `contracts/openapi/<service>.v1.yaml` — one hand-written OpenAPI 3.1 document per service. The major version is in the file name and in the URL path (`/v1/…​`); a breaking change requires a new major and a new file.
- `contracts/conformance/<service>/` — a Schemathesis test pack that any implementation must pass to claim conformance. Every sidecar page has a Conformance section with the command.

Three conventions hold across all four contracts:

- **Errors** are RFC 7807 problem documents (`application/problem+json`) on every endpoint.
- **Authentication** is a per-service bearer token (`Authorization: Bearer <token>`). The core reads the value from the environment variable named by `services.<name>.token_env`; the sidecar reads it from its own variable. The two must match. Both bundled implementations treat a blank token as "accept every request", which is acceptable only on an isolated workstation.
- **Liveness** is `GET /healthz`, which answers `200` with `{"status":"ok"}` on every service and is the only endpoint outside `/v1` and the only one that needs no token.

Each service is addressed through `services.<name>.endpoint`. The checked-in defaults for the bundled services are the compose-network names `http://iac:8082` and `http://notifications:8080`; `mapping` and `authz` ship with `enabled: false` and an empty `endpoint`, which you point at your own implementation when you enable them. Only the IaC service is mandatory. See [the `services` section](../configuration.md#config-services) of the configuration reference.

## The generated clients

`core/src/clients/{authz,iac,mapping,notifications}/` is **generated code**, produced from the contracts with `openapi-python-client`. Do not hand-edit it.

After changing a contract, regenerate the client for that service or the core keeps speaking the old shape. The command, the reason the generator drops the SPDX headers, and how to put them back are in [Regenerating sidecar clients](../../guides/development.md#regenerating-clients).

## Next steps

- [Core API](core.md) for the routes a client of Kumoss calls.
- [Deploy to production](../../guides/deploy-to-production.md) for which sidecars to enable, replace, or leave off.
- [Configuration](../configuration.md) for the `services` block that wires all four.
