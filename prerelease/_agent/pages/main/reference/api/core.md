# Core API

Source: https://inditextech.github.io/kumoss/prerelease/main/reference/api/core/

The core exposes 20 routes across ten routers in `core/src/api/v1/`. This page is derived from those routers, which are the only source of truth: the core has no hand-written specification.

Every router is mounted under `/v1` on an application created with `root_path="/api"`, so the reverse proxy publishes the routes as `/api/v1/…​`. Paths below are written with that prefix.

## The authentication rule

**Authentication is a per-route dependency, not middleware.** Every route under `/v1` except `GET /v1/auth/config` declares the authentication dependency, or one of the two role wrappers built on it. A router added without one of these is public.

The dependency behaves in one of two ways:

- **Blank `oidc.issuer_url`** (the checked-in default) — authentication is disabled. Every request resolves to a fixed local development identity, provisioned as a real row in the users table with the top role of both groups.
- **`oidc.issuer_url` set** — the dependency requires an `Authorization: Bearer <jwt>`, validates it against the issuer’s JWKS, and maps the `(issuer, subject)` pair to a users row, creating it on first sight. A missing or invalid token is `401` with a `WWW-Authenticate: Bearer` challenge.

Two independent role groups gate the routes, and both live in the core database:

- The **operation role** (`developer` < `devops`) gates Infrastructure as Code work. Falling short is `403 Requires operation role '<role>' or higher`.
- The **panel role** (`viewer` < `editor` < `admin`, nullable) gates `/v1/admin/*`. Falling short is `403 Requires admin-panel role '<role>' or higher`.

Beyond the role check, a per-session access check applies: the owner may always read and write; a non-owner with any panel role may read only; everyone else receives `403 Not the session owner`. See [Roles and permissions](../roles-and-permissions.md) for the full matrix.

The whole surface is summarized here and then described router by router.

| Route | Requires | Returns |
| --- | --- | --- |
| `GET /api/v1/auth/config` | nothing (public) | `200` OIDC settings |
| `GET /api/v1/users/me` | any signed-in user | `200` identity and roles |
| `POST /api/v1/iac/generate` | operation `developer` | `202` session id |
| `POST /api/v1/iac/drift` | operation `devops` | `202` session id |
| `POST /api/v1/iac/import` | operation `developer` | `202` session id |
| `POST /api/v1/iac/apply` | operation `developer` | `202` session id |
| `POST /api/v1/manifest/probe` | operation `developer` | `200` what the root module needs |
| `GET /api/v1/events/subscribe/{session_id}` | read access to the session | `200` event stream |
| `PUT /api/v1/repository/pr` | operation `developer`, owner | `201` pull request |
| `PUT /api/v1/repository/pr/merge` | operation `developer`, owner | `204` no content |
| `POST /api/v1/repository/parse` | operation `developer` | `200` resolved URL and Terraform roots |
| `GET /api/v1/sessions/list` | any signed-in user | `200` page of summaries |
| `GET /api/v1/sessions?id={session_id}` | read access to the session | `200` session aggregate |
| `GET /api/v1/admin/sessions/list` | panel `viewer` | `200` page of summaries |
| `GET /api/v1/admin/sessions?id={session_id}` | panel `viewer` | `200` session aggregate |
| `PATCH /api/v1/admin/sessions/{session_id}/toggle_lock` | panel `editor` | `200` lock state |
| `GET /api/v1/admin/users` | panel `admin` | `200` page of users |
| `PUT /api/v1/admin/users/{user_id}/roles` | panel `admin` | `200` updated user |
| `POST /api/v1/notifications` | any signed-in user | `202` delivery id |

## Infrastructure as Code

Prefix `/v1/iac`. Four routes, one per operation. All four are **asynchronous**: they validate the request, resolve or create the session, schedule the pipeline as a background task, and answer `202 Accepted` with nothing but the session id. Progress arrives over the event stream.

```json
{"session_id": "917d0485-a0a2-4c34-8f33-a89d28aba9b0"}
```

| Route | Minimum role | Notes |
| --- | --- | --- |
| `POST /api/v1/iac/generate` | `developer` | Generates, validates, and prepares IaC from a natural-language query. |
| `POST /api/v1/iac/drift` | `devops` | Detects and remediates drift. `is_partial: true` scopes the round to the resources named in the query. |
| `POST /api/v1/iac/import` | `developer` | Brings unmanaged resources under Terraform management. `is_partial: true` limits it to the resources named in the query. See [Import infrastructure](../../guides/import-infrastructure.md). |
| `POST /api/v1/iac/apply` | `developer` | Applies the plan pinned by the session’s last successful generate round. No re-plan happens at apply time. |

`generate`, `drift` and `import` share a request body. Exactly one of `repo_uri` (a first call, which opens a session) or `session_id` (an iteration call on an existing session) must be present; supplying both or neither is a validation error.

| Field | First call | Meaning |
| --- | --- | --- |
| `q` | required | The user’s query for this call. At least one character. |
| `repo_uri` | required | `https://` repository URI with a host; SSH (`git@host:path`, `ssh://`), `git://`, `http://`, `file://` and local paths are `422`. May carry a userinfo username (for example `https://org@dev.azure.com/…​`) but must not embed a password or token; an empty password (`user:@host`) is rejected too. |
| `root_module_path` | optional | Repository-relative path to the root module, for example `environments/dev`. Defaults to the repository root. An absolute path or one containing a `..` segment is rejected. After the clone, the path must resolve, symlinks included, to an existing directory inside the repository, or the session ends `FAILED` with `runner failed: root_module_path '<path>' is not a directory inside the repository`. First call only — iteration calls inherit it from the session. The former name `iac_path` is still accepted as a deprecated alias; prefer `root_module_path`. |
| `manifest` | optional | Answers for the root module’s inputs: `{"variables": [{"name", "value", "sensitive"}], "var_files": […​], "scopes": {"<provider>": "<scope id>"}}`. Needed when [`POST /api/v1/manifest/probe`](#manifest) reports `needs_input`; the session saves them to the module’s manifest before running. First call only. |
| `project_identifier` | optional | What the user named the repository before it was resolved, for example `sistemas-kumoss-rsg-esc1-dev`: the `project_identifier` that `POST /api/v1/repository/parse` returned. 1 to 1024 characters, trimmed; dropped when empty or equal to `repo_uri`, and rejected when it embeds a password or token, since it is committed with the manifest. Before any session is created the core resolves it through the [mapping sidecar](mapping.md) and rejects it with `422` unless it resolves to `repo_uri`. The session records it, writes it to the module’s [manifest](../root-module-manifest.md) and sends it to the IaC sidecar as the [`Kumoss-Project` header](iac.md#project) on every command, apply included. First call only. |
| `session_id` | omit | On an iteration call, the session to continue. Only `q` (and `is_partial`) may accompany it; `root_module_path`, `project_identifier` and `manifest` are rejected. |
| `is_partial` | optional | `drift` and `import` only, and not gated on which call it is — a first call carrying `repo_uri` may set it. Defaults to `false`. When true, `q` must be non-empty: a blank query is rejected with `Partial drift detection requires a non-empty `q`.` (`Partial import requires a non-empty `q`.` for import). |

There is no provider or scope field. The session’s providers are the ones the root module’s `required_providers` declares, and their scopes come from the module’s [manifest](../root-module-manifest.md). The former `terraform_providers` and `scope_id` fields are gone; the request model ignores unknown fields, so a client that still sends them gets no error, and no effect either.

`apply` takes only `session_id`, which is required.

Failures on these three routes:

- `400` — the repository URI was rejected as unreachable or not allowed.
- `403` — the operation role is too low, the caller is not the owner of the session named by `session_id`, or, on an iteration call or `apply`, the authorization sidecar denied one of the session’s provider scopes.
- `404` — an iteration call referenced an unknown session, or the mapping sidecar cannot resolve a first call’s `project_identifier` (with the mapper’s own explanation).
- `409` — `apply` only, and only when the session’s plan is locked: `Session <id> is blocked; apply is not allowed.`
- `422` — the body failed the validation rules above, or a first call’s `project_identifier` does not resolve to its `repo_uri`. With `services.mapping` disabled the identifier resolves to itself, so any identifier other than `repo_uri` is `422`.
- `502`, `504` — the mapping sidecar failed or timed out while checking `project_identifier`, as for `POST /api/v1/repository/parse`.

A `202` is a promise that a round was scheduled, not that it succeeded. If the session is already running, or already finished, the background runner cannot take the session lock and exits without starting — the `202` has already been sent. Everything after the `202` is visible only on the event stream and in the session detail.

A first call is authorized after the `202`, inside the session: the providers and scopes to check are only known once the manifest has been read, so the session sets the manifest up, asks the authorization sidecar about every provider scope before saving anything, and then records the pairs on the session. A denial, or a module that still needs input the call did not carry, ends the session `FAILED` with `runner failed: <reason>` before any manifest, secret or commit is written. Iteration calls and `apply` are authorized synchronously from the recorded pairs. See [Authorization sidecar API](authz.md).

## Manifest

Prefix `/v1/manifest`. One route, requiring operation role `developer`.

`POST /api/v1/manifest/probe` tells a client what a root module needs before a session can run on it. The body is `{"repo_uri": "<uri>", "root_module_path": "<path>"}` (the path is optional and defaults to the repository root; the same URI and path rules as on `generate` apply). The core clones the repository’s default branch, inspects the module and compares it with its committed `kumoss.yaml`. It reads only, and never returns variable values.

```json
{
  "status": "not_found",
  "needs_input": true,
  "missing_variables": [
    {"name": "db_password", "type": "string", "description": "",
     "required": true, "sensitive": true}
  ],
  "selectable_var_files": [
    {"path": "envs/dev.tfvars", "selected": false, "sets": ["region"]}
  ],
  "missing_var_files": [],
  "missing_scopes": [{"provider": "azurerm", "source": "hashicorp/azurerm"}],
  "provider_changes": []
}
```

`status` is `not_found` (no manifest yet), `up_to_date`, or `drifted` (the module changed since the manifest was written). When `needs_input` is true, the first `generate`, `drift` or `import` call must carry the answers in `manifest`; when it is false the session sets the manifest up on its own. A repository that is unreachable or a path that is not a directory in it is `400`, an unreadable configuration or manifest is `422`, and a failed clone is `502`. The whole model is in [Root module manifest](../root-module-manifest.md).

## Events

Prefix `/v1/events`. One route.

`GET /api/v1/events/subscribe/{session_id}` streams a session’s progress as Server-Sent Events. It requires a signed-in caller with read access to the session — the owner, or any user with a panel role.

The response is `text/event-stream` with `Cache-Control: no-cache`, `Connection: keep-alive`, and `X-Accel-Buffering: no`, the last of which stops the reverse proxy from buffering the stream. The first line is a `: keepalive` comment; every subsequent event is one JSON object:

```text
data: {"status_msg": "GENERATING", "detail": {"message": "..."}}
```

`status_msg` is the session’s current status name. The message is sanitized by removing double quotes before it is embedded. The server polls the session’s status every five seconds and closes the stream when the status becomes `COMPLETED`, `UNCOMPLETED` (a rejected round), or `FAILED`, or when the configured iteration ceiling (`orchestration.max_session_events_iteration`) is reached. Reaching the ceiling closes the connection but preserves the session, so a client may reconnect.

Both the token and session access are checked once, at connect time. An unknown session is `404`; no read access is `403`.

The web application consumes this with `fetch` and a `ReadableStream` rather than `EventSource`, because `EventSource` cannot send an `Authorization` header. See [Follow a session](../../guides/follow-a-session.md).

## Repository operations

Prefix `/v1/repository`. Three routes, all requiring operation role `developer`.

`PUT /api/v1/repository/pr` creates a pull request from the session’s working branch. The body is `{"session_id": "<uuid>"}`. The caller must own the session. On success the answer is `201` with the pull request:

```json
{"id": 42, "url": "https://.../pull/42", "status": "active"}
```

`PUT /api/v1/repository/pr/merge` merges the session’s **most recently opened** pull request into the default branch at the git provider. The body is the same `{"session_id": "<uuid>"}`. The caller must own the session. Success is `204` with no content. A locked session is `409 Session <id> is blocked; PR merge is not allowed.`, an unknown session or a session with no pull requests is `404`.

`POST /api/v1/repository/parse` resolves a repository through the [mapping sidecar](mapping.md), clones it, and returns the resolved clone URL with the Terraform root-module directories it found, as POSIX paths relative to the repository root. The body is `{"repo_uri": "<input>"}`, where the input is a full `https://` URI or an identifier the mapper accepts — with the bundled mapper, a bare repository name such as `my-iac`. This route takes no session, so there is no ownership check — the wizard calls it as soon as the repository is entered.

```json
{
  "repo_url": "https://github.com/MySuperOrg/my-iac.git",
  "project_identifier": "my-iac",
  "roots": [".", "environments/dev", "environments/prod"]
}
```

`project_identifier` is the input, trimmed and echoed. Later calls (`manifest/probe`, `generate`, `drift`, `import`) must send the returned `repo_url` as `repo_uri`: they accept `https://` URIs only and do not resolve names. The session’s first call may also send `project_identifier` back, so the session and the module’s manifest record what the user named the repository; the wizard does. While `services.mapping` is disabled the input is used as is, so it must already be a URI.

An input the mapper cannot resolve is `404` with the mapper’s own explanation; a mapper that times out is `504`, and one that fails or answers off-contract is `502`. An empty input, or one that is (or resolves to) a URI that is not `https://` or embeds a password or token, is `422`. A repository `git ls-remote` cannot reach is `400`, and a failed clone or scan is `502`. The `400` and the clone `502` carry the fixed detail "Repository is not reachable or access was denied."; git’s own output is only logged. The detection rules behind the answer are in [Repository layout](../repository-layout.md).

## Authentication

Prefix `/v1/auth`. One route.

`GET /api/v1/auth/config` is **the only public route under `/v1`**, deliberately so: the single-page application has to read it before it can log in at all. Outside `/v1`, the framework’s interactive documentation — `/api/docs`, `/api/redoc`, and `/api/openapi.json` — is served without authentication as well. It returns the four non-secret OIDC settings, taken straight from `config.yaml`:

```json
{
  "issuer_url": "",
  "client_id": "",
  "audience": "",
  "scope": "openid profile email",
  "artifact_metadata_header_prefix": "x-amz-meta-"
}
```

A blank `issuer_url` tells the browser that authentication is disabled and it should use the local development identity. See [Enable authentication](../../guides/enable-authentication.md).

`artifact_metadata_header_prefix` is not configurable. It is derived from `storage.provider` — `x-amz-meta-` for S3 and RustFS, `x-ms-meta-` for an Azure storage account — and is how the browser knows which header names carry an artifact’s metadata when it reads one from a pre-signed URL. The core never reads that metadata itself, so this is the only way the client can learn it. See [Networking and TLS](../../guides/production/networking-and-tls.md) for the CORS rules that must expose those headers.

The authorization sidecar is not reached through a route of its own: the core consults it from the IaC routes, once per provider scope of the session’s root module. See [Authorization sidecar API](authz.md).

## Users

Prefix `/v1/users`. One route.

`GET /api/v1/users/me` returns the authenticated caller’s identity and roles, and is what the browser calls to learn what to render:

```json
{
  "id": 1,
  "email": "dev@kumoss.local",
  "display_name": "Local Developer",
  "operation_role": "devops",
  "panel_role": "admin"
}
```

`id` is the database primary key, not the token subject. `email` and `display_name` may be null. `panel_role` is null for a user with no admin-panel access.

## Sessions

Prefix `/v1/sessions`. Two routes, both open to any signed-in user.

`GET /api/v1/sessions/list` returns a page of session summaries. The list is **always** scoped to the caller’s own sessions — there is no parameter that widens it.

| Parameter | Default | Meaning |
| --- | --- | --- |
| `page` | `1` | One-based page number, minimum 1. |
| `page_size` | `20` | Items per page, 1 to 100. |
| `operation` | none | Filter by operation type. |
| `status` | none | Filter by the session’s **most recent** status. |
| `search` | none | Partial match on the first query, the workspace URI, or the session id. Up to 200 characters. |

The envelope carries `items`, `total`, `page`, `page_size`, and `total_pages`. Each item resolves server-side everything the list view renders: `uuid`, `username`, `operation`, `providers`, `first_query`, `workspace` (URI, branch, root path), `current_status`, the `in_flight` and `is_blocked` flags, and the timestamps. `username` is the owning user’s e-mail, or `user-<id>` when the user has none; the name is historical, and it is a response field only — there is no `username` query parameter. `providers` lists the Terraform providers of the session’s root module as `[{"name": "azurerm", "scope_id": "<subscription id>"}]`, with a null `scope_id` for providers that have no scope; it is empty until the session’s first call has set the manifest up. It replaces the former `provider` and `scope_id` fields.

`GET /api/v1/sessions?id={session_id}` returns the full session aggregate: the summary fields and one entry in `rounds` per generation round. Each round carries its own statuses, its `reports`, `compliance_checks`, `plans`, and `code_changes` artifacts as client-fetchable URLs, oldest first, and its `pull_requests`. Each `compliance_checks` entry also carries the check’s `passed` verdict; the list is empty when the round was not checked.

Pass `include_chat_history=true` to also populate `chat_history` with the session’s conversation: one `{"user": …, "assistant": …}` turn per finished round, oldest first. The `user` side is the query as the caller typed it; the `assistant` side states how that round turned out and what the caller can do next. A round whose reply could not be produced contributes no turn, so the list can be shorter than `rounds`. That variant always reads fresh from the database, so status polling should stay on the default. The caller must be the owner or hold a panel role; an unknown session is `404`.

This route never returns the internal conversation the backend feeds to the LLM. That record is admin-only — see below.

## Admin

Prefix `/v1/admin`. Five routes. The whole router requires a panel role, so `viewer` is the floor for every route in it; three routes raise the floor further.

| Route | Panel role | Returns |
| --- | --- | --- |
| `GET /api/v1/admin/sessions/list` | `viewer` | A page of session summaries across all users. |
| `GET /api/v1/admin/sessions?id={session_id}` | `viewer` | Any session’s full aggregate. |
| `PATCH /api/v1/admin/sessions/{session_id}/toggle_lock` | `editor` | The session’s new lock state. |
| `GET /api/v1/admin/users` | `admin` | A page of users with their roles. |
| `PUT /api/v1/admin/users/{user_id}/roles` | `admin` | The updated user. |

`GET /api/v1/admin/sessions/list` takes the same `page`, `page_size`, `operation`, `status`, and `search` parameters as the caller-scoped list, plus `user_email`, which partial-matches the owning user’s e-mail and accepts up to 254 characters. The response envelope is identical.

`GET /api/v1/admin/sessions?id={session_id}` is the unrestricted counterpart of the session detail route: same response and the same `include_chat_history` parameter, but no ownership check beyond the panel role. An unknown session is `404`.

It adds one parameter of its own. `include_history=true` populates `history` with the internal conversation the backend feeds to the LLM. That record carries no contract: its shape follows whatever the prompting strategy needs, and it may contain raw tool output, validation notes, and status text. Treat it as debugging material, never as the caller’s conversation. Either history parameter reads fresh from the database.

`PATCH /api/v1/admin/sessions/{session_id}/toggle_lock` takes `{"locked": true}` or `{"locked": false}` and answers with the resulting state. `true` blocks both apply and pull-request merge on that session; `false` releases them. An unknown session is `404`.

```json
{"uuid": "917d0485-a0a2-4c34-8f33-a89d28aba9b0", "is_blocked": true}
```

`GET /api/v1/admin/users` takes `page`, `page_size`, and a `search` that partial-matches e-mail or display name, up to 254 characters. Each item extends the `/users/me` shape with the `issuer`, the `subject`, and `created_at`.

`PUT /api/v1/admin/users/{user_id}/roles` is a **full-state** assignment, not a patch: the body is `{"operation_role": "devops", "panel_role": "editor"}` and whatever it omits is cleared. `panel_role` is optional and setting it to null removes all admin-panel access. `user_id` is the database primary key. An unknown user is `404`. One case is refused outright: a panel admin removing their own `admin` role is `409 A panel admin cannot remove their own admin role.`

Note what is **not** here. There is no route to delete a user or a session, and a panel role never grants the right to act on another user’s session — continuing it, opening or merging its pull request, and applying it all remain owner-only.

## Notifications

Prefix `/v1/notifications`. One route, open to any signed-in user.

`POST /api/v1/notifications` submits a user-originated notification — today, the support request typed into the web application’s header — and the core relays it to the notifications sidecar. The client only describes the event and the message; the core builds the rest of the sidecar contract’s `NotificationRequest` server-side, so the browser neither holds nor can forge it:

- the `audience`, from the caller and the users store;
- the `subject`, from the `kind`, the caller’s e-mail and the session id;
- the `severity`: always `info` for user-originated notifications;
- the `context`: the client’s extras plus, with a `session_id`, the session read from the database — its facts (owner, operation, providers and their scopes, repository, branch, root module path, project identifier, first request), its current status, whether it is locked, and the url of every pull request opened in it;
- the `links`: with a `session_id`, an **Open session** link (when `http.public_url` is set) and one per pull request.

Without a `session_id` the notification is raw: only the client’s extras are attached. With one, the caller needs read access to the session (`403` otherwise, `404` for an unknown session). Unknown fields are rejected.

| Field | Required | Constraint |
| --- | --- | --- |
| `kind` | yes | Event category, dotted lowercase, for example `support.user_question`. 1 to 128 characters. |
| `body` | yes | 1 to 16384 characters. |
| `session_id` | no | UUID of the session the notification is about. |
| `context` | no | Free-form object of event-specific extras, for example what triggered the request. Session fields read by the core take precedence. |

Success is `202` with the sidecar’s delivery id:

```json
{"delivery_id": "3f2504e0-4f89-11d3-9a0c-0305e82c3301"}
```

Unlike the pipeline’s own best-effort notifications, this route tells the caller when nothing was delivered: `502 Notification was not delivered.` if the sidecar did not accept it, and `503 Notifications are disabled.` if the sidecar is switched off in the configuration.

## Next steps

- [Roles and permissions](../roles-and-permissions.md) for the complete permission matrix behind the role columns above.
- [HTTP APIs](index.md) for the sidecar contracts the core calls.
- [Make a request](../../guides/make-a-request.md) for the same flow from the web application.
