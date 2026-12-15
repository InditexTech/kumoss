// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

// ─── Shared Types ───────────────────────────────────────────

/**
 * A Terraform provider type name as declared by the root module
 * (`azurerm`, `google`, `aws`, `vsphere`, `random`…). Open-ended: the
 * providers come from the module's manifest, not from a fixed list.
 */
export type TerraformProvider = string;

/** A provider a session runs with, and its scope id when it has one. */
export interface ProviderScopeRef {
  name: string;
  scope_id: string | null;
}
export type HistoryRole = "user" | "assistant";

export interface HistoryEntry {
  role: HistoryRole;
  content: string;
}

// Raw conversation turn as returned by the backend's History.serialize()
// (exposed via GET /sessions?id={id}&include_chat_history=true). One turn
// per finished round, oldest first.
export interface RawHistoryTurn {
  user: string;
  assistant: string;
}

// Converts backend {user, assistant} turn pairs into the flat
// {role, content} HistoryEntry[] the UI consumes. Tolerates entries
// already in {role, content} form (mock data / future backend).
export function normalizeHistory(
  raw: unknown[] | null | undefined,
): HistoryEntry[] {
  if (!raw) return [];
  const result: HistoryEntry[] = [];
  for (const entry of raw) {
    const obj = entry as Record<string, unknown>;
    if ("role" in obj && "content" in obj) {
      result.push(obj as unknown as HistoryEntry);
    } else if ("user" in obj && "assistant" in obj) {
      result.push({ role: "user", content: String(obj.user) });
      result.push({ role: "assistant", content: String(obj.assistant) });
    }
  }
  return result;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages?: number;
}

// ─── IaC Operations (/api/v1/iac/*) ─────────────────────────
// URI-driven, session-iterating model: first call provides repo_uri
// (+ optional root_module_path and manifest answers); iteration calls
// provide session_id only. Providers and their scopes come from the root
// module's manifest.

export interface BaseIacRequest {
  repo_uri?: string | null;
  session_id?: string | null;
  q: string;
  root_module_path?: string | null;
  /**
   * First call only: what the user typed for the repository, as
   * `/v1/repository/parse` echoed it. The core checks it resolves to
   * `repo_uri` and ignores it when it is `repo_uri` itself.
   */
  project_identifier?: string | null;
  /** First call only: answers for what the manifest probe reported missing. */
  manifest?: ManifestAnswers | null;
}

// ─── Root module manifest (/api/v1/manifest/*) ──────────────
// The inputs a root module needs, probed before the first call; the
// answers ride with that call and are saved to the module's manifest.

/** JSON value of a Terraform input variable. */
export type ManifestValue =
  | string
  | number
  | boolean
  | null
  | ManifestValue[]
  | { [key: string]: ManifestValue };

export interface ManifestVariableAnswer {
  name: string;
  value: ManifestValue;
  /** Store as a secret; omit to keep the variable's classification. */
  sensitive?: boolean;
}

export interface ManifestAnswers {
  variables: ManifestVariableAnswer[];
  /** Optional var files, in order; omit to keep the current selection. */
  var_files?: string[];
  /** Scope id per provider type name (e.g. `{ azurerm: "<subscription id>" }`). */
  scopes?: Record<string, string>;
}

export interface ManifestProbeRequest {
  repo_uri: string;
  root_module_path?: string | null;
}

/** A provider of the module that needs a scope id and has none saved yet. */
export interface ManifestMissingScope {
  /** Provider type name (`azurerm`, `google`, `aws`, `oci`). */
  provider: string;
  /** The provider's registry source (e.g. `hashicorp/azurerm`). */
  source: string;
}

export interface ManifestVariable {
  name: string;
  /** HCL type as declared (e.g. `map(string)`); null when untyped. */
  type: string | null;
  description: string;
  required: boolean;
  /** Declared sensitive: always stored as a secret. */
  sensitive: boolean;
}

export interface ManifestVarFile {
  path: string;
  /** Variables the file sets: picking it answers those that are missing. */
  sets: string[];
}

export interface ManifestProviderChange {
  name: string;
  before: string | null;
  after: string | null;
}

export interface ManifestProbeResponse {
  status: "not_found" | "up_to_date" | "drifted";
  needs_input: boolean;
  /** To answer; those a picked var file sets need no answer while it stays picked. */
  missing_variables: ManifestVariable[];
  selectable_var_files: ManifestVarFile[];
  /** The current pick among `selectable_var_files`, in order (a later file wins). */
  selected_var_files: string[];
  missing_var_files: string[];
  provider_changes: ManifestProviderChange[];
  missing_scopes: ManifestMissingScope[];
}

export type GenerateRequest = BaseIacRequest;

export interface DriftRequest extends BaseIacRequest {
  is_partial?: boolean;
}

/** A partial import requires a non-empty `q` naming what to import. */
export interface ImportRequest extends BaseIacRequest {
  is_partial?: boolean;
}

/** Apply reuses the session's stored plan; it takes no query or targets. */
export interface ApplyRequest {
  session_id: string;
}

export interface IacSessionResponse {
  session_id: string;
}

// ─── Repository / PR (/api/v1/repository/*) ─────────────────

export interface CreatePrRequest {
  session_id: string;
}

export interface MergePrRequest {
  session_id: string;
}

/** Response of PUT /repository/pr. */
export interface PullRequestDTO {
  id: number;
  url: string;
  status: string;
}

// ─── Sessions (/api/v1/sessions/*) ─────────────────────────

export type OperationType = "generate" | "drift" | "import";

/** Which field a sessions-list `search` matches (`all`: any of them). */
export type SessionSearchField = "all" | "query" | "repository" | "session_id";

export type SessionStatus =
  | "started"
  | "filtering"
  | "generating"
  | "validating"
  | "reconciling"
  | "apply"
  | "applied"
  | "report"
  | "completed"
  | "uncompleted"
  | "failed";

/**
 * Statuses a finished round rests on: `completed` (succeeded), `uncompleted`
 * (filter-rejected — no `completed` follows), `applied` (an apply ran,
 * whatever its outcome) and `failed` (exception).
 */
export const TERMINAL_STATUSES: SessionStatus[] = [
  "completed",
  "uncompleted",
  "applied",
  "failed",
];

/**
 * Statuses that close the session for good: the backend refuses any new
 * round (generate, drift, import or apply) on them with a 409.
 */
export const CLOSED_STATUSES: SessionStatus[] = ["applied", "failed"];

export interface StatusEntry {
  status: SessionStatus;
  message: string | null;
  created_at: string;
}

/**
 * A client-fetchable artifact produced during a round. `id` is the pk of
 * the typed row (report / plan / code change), not the storage row.
 */
export interface ArtifactRef {
  id: number;
  url: string;
  content_type: string | null;
  file_size_bytes: number | null;
  created_at: string;
}

/** The stored report flavour; same value as the artifact's filename prefix. */
export type ReportType = "generate" | "drift" | "import" | "apply";

export interface ReportRef extends ArtifactRef {
  type: ReportType;
}

/**
 * The stored plan flavour: a drift diff, or the plan it produced.
 *
 * Not a field of `TerraformPlanRef` — the backend keeps it on the stored
 * object's `type` metadata and never in the database, so it is read with
 * `fetchPlanType(url)` rather than served in the read model.
 */
export type PlanType = "plan" | "drift";

/** A compliance check artifact plus the verdict stored alongside it. */
export interface ComplianceCheckRef extends ArtifactRef {
  passed: boolean;
}

export interface TerraformPlanRef extends ArtifactRef {
  targets: string[];
}

export interface CodeChangeRef extends ArtifactRef {
  file_name: string;
}

/**
 * `provider` is the enum token (e.g. "GITHUB"), not the host name.
 * `number` is the pull request's id at the provider.
 */
export interface PullRequestRef {
  provider: string;
  url: string;
  number: number;
}

/**
 * One generation round with its statuses and artifacts.
 *
 * Every artifact list is ordered oldest to newest. A round can hold
 * several reports and several plans — a drift pass stores the drift
 * diff and the plan it produced, plus one plan per validation
 * iteration — and telling those apart means reading each object's
 * `type` metadata; the payload does not carry it.
 */
export interface RoundDetail {
  id: number;
  number: number;
  query: string;
  statuses: StatusEntry[];
  reports: ReportRef[];
  compliance_checks: ComplianceCheckRef[];
  plans: TerraformPlanRef[];
  code_changes: CodeChangeRef[];
  pull_requests: PullRequestRef[];
  created_at: string;
}

export interface WorkspaceRef {
  uri: string;
  branch: string;
  root_path: string | null;
}

export interface SessionSummary {
  uuid: string;
  username: string | null;
  operation: OperationType;
  /** Empty until the session's setup has run. */
  providers: ProviderScopeRef[];
  first_query: string | null;
  workspace: WorkspaceRef;
  current_status: SessionStatus;
  in_flight: boolean;
  is_blocked: boolean;
  created_at: string;
  updated_at: string;
}

/**
 * Full session aggregate. Statuses, pull requests and artifacts all
 * live inside their round; every status row belongs to a round, so the
 * session's flat timeline is `rounds.flatMap((r) => r.statuses)` —
 * `rounds` is ordered by `(number, id)` and each round's statuses by
 * `(created_at, id)`, so that concatenation is chronological.
 * `current_status` is the cheap latest-status field for polling.
 * `chat_history` is populated only when requested via
 * `?include_chat_history=true`.
 */
export interface SessionDetail extends SessionSummary {
  rounds: RoundDetail[];
  chat_history?: RawHistoryTurn[] | null;
}

/**
 * The admin aggregate: the same read model plus `history`, the internal
 * record the backend feeds to the LLM. That record carries no contract —
 * its shape follows whatever the prompting strategy needs — so render it
 * as debugging material only, never as the user's conversation. Populated
 * only when requested via `?include_history=true`.
 */
export interface AdminSessionDetail extends SessionDetail {
  history?: RawHistoryTurn[] | null;
}

export type PaginatedSessionSummary = PaginatedResponse<SessionSummary>;

// ─── Events / SSE (/api/v1/events/subscribe/{id}) ───────────
// The stream re-emits the session's *last* status every ~5s (duplicates
// are normal) and closes server-side after COMPLETED, UNCOMPLETED, APPLIED
// or FAILED. A rejected round rests on UNCOMPLETED (no COMPLETED follows);
// the client still closes on first terminal receipt.

/** SSE carries the UPPERCASE enum NAME; REST uses the lowercase value. */
export type SseStatus = Uppercase<SessionStatus>;

export interface SessionEventData {
  status_msg: SseStatus;
  detail: {
    message: string;
  };
}

// ─── Auth (/api/v1/auth/*) ──────────────────────────────────

/** Public bootstrap settings; blank issuer_url = auth disabled (dev mode). */
export interface AuthConfigResponse {
  issuer_url: string;
  client_id: string;
  audience: string;
  scope: string;
  /**
   * Prefix the deployed object store puts on metadata keys when serving
   * an object — `x-amz-meta-` for S3-API stores, `x-ms-meta-` for Azure
   * Blob. Backend-computed from `storage.provider`: the SPA never learns
   * which store is behind it, only how to address its metadata.
   */
  artifact_metadata_header_prefix: string;
}

// ─── Users & Roles (/api/v1/users/*, /api/v1/admin/*) ───────
// Two strictly hierarchical role groups; order encodes the hierarchy.

export const OPERATION_ROLES = ["developer", "devops"] as const;
export type OperationRole = (typeof OPERATION_ROLES)[number];

export const PANEL_ROLES = ["viewer", "editor", "admin"] as const;
export type PanelRole = (typeof PANEL_ROLES)[number];

export function operationRoleAtLeast(
  role: OperationRole | null | undefined,
  minimum: OperationRole,
): boolean {
  if (!role) return false;
  return OPERATION_ROLES.indexOf(role) >= OPERATION_ROLES.indexOf(minimum);
}

export function panelRoleAtLeast(
  role: PanelRole | null | undefined,
  minimum: PanelRole,
): boolean {
  if (!role) return false;
  return PANEL_ROLES.indexOf(role) >= PANEL_ROLES.indexOf(minimum);
}

export interface UserMeResponse {
  id: number;
  email: string | null;
  display_name: string | null;
  operation_role: OperationRole;
  panel_role: PanelRole | null;
}

export interface AdminUserEntry extends UserMeResponse {
  issuer: string;
  subject: string;
  created_at: string;
}

export type PaginatedUsers = PaginatedResponse<AdminUserEntry>;

/** Full-state PUT; `panel_role: null` clears panel access. */
export interface UpdateUserRolesRequest {
  operation_role: OperationRole;
  panel_role: PanelRole | null;
}

export interface SessionLockResponse {
  uuid: string;
  is_blocked: boolean;
}
