// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

/**
 * The only default handlers the suite relies on: the /api/v1/sessions
 * list and detail pair served out of `mockState`, plus /api/v1/auth/config
 * (see `authConfigHandler`). Anything else a test needs, it registers
 * itself with `server.use(...)` — there are ~54 such overrides across the
 * suite, which is the intended pattern.
 */

import { http, HttpResponse } from "msw";
import { mockState } from "./factories";
import type {
  AdminSessionDetail,
  AuthConfigResponse,
  PaginatedSessionSummary,
  SessionDetail,
  SessionSummary,
  UserMeResponse,
} from "@/types/api";

/** What the SPA bootstrap reads. S3/RustFS prefix, auth disabled. */
export const DEFAULT_AUTH_CONFIG: AuthConfigResponse = {
  issuer_url: "",
  client_id: "",
  audience: "",
  scope: "openid profile email",
  artifact_metadata_header_prefix: "x-amz-meta-",
  documentation_url: "https://inditextech.github.io/kumoss/",
  documentation_icon_url: "",
};

/**
 * `setup.ts` loads this into the real `services/auth` singleton before the
 * suite runs, so metadata reads go through production code rather than the
 * fallback prefix. A blank `issuer_url` keeps `isOidcEnabled()` false,
 * which every existing test already assumes.
 */
export function authConfigHandler(config: AuthConfigResponse) {
  return http.get("/api/v1/auth/config", () => HttpResponse.json(config));
}

export function toSummary(detail: SessionDetail): SessionSummary {
  return {
    uuid: detail.uuid,
    username: detail.username,
    operation: detail.operation,
    providers: detail.providers,
    first_query: detail.first_query,
    workspace: detail.workspace,
    current_status: detail.current_status,
    in_flight: detail.in_flight,
    is_blocked: detail.is_blocked,
    created_at: detail.created_at,
    updated_at: detail.updated_at,
  };
}

export interface ListQuery {
  page: number;
  pageSize: number;
  search: string;
  status: string;
  operation: string;
  userEmail: string;
}

export function readListQuery(request: Request): ListQuery {
  const url = new URL(request.url);
  return {
    page: Number(url.searchParams.get("page") ?? "1"),
    pageSize: Number(url.searchParams.get("page_size") ?? "20"),
    search: url.searchParams.get("search") ?? "",
    status: url.searchParams.get("status") ?? "",
    operation: url.searchParams.get("operation") ?? "",
    userEmail: url.searchParams.get("user_email") ?? "",
  };
}

/** `search` is a partial match over the same columns the backend indexes. */
export function filterSessions(
  items: SessionDetail[],
  query: ListQuery,
): SessionSummary[] {
  const needle = query.search.toLowerCase();
  return items
    .filter((s) => !query.status || s.current_status === query.status)
    .filter((s) => !query.operation || s.operation === query.operation)
    .filter(
      (s) =>
        !query.userEmail ||
        (s.username ?? "")
          .toLowerCase()
          .includes(query.userEmail.toLowerCase()),
    )
    .filter(
      (s) =>
        !needle ||
        (s.username ?? "").toLowerCase().includes(needle) ||
        (s.first_query ?? "").toLowerCase().includes(needle) ||
        s.workspace.uri.toLowerCase().includes(needle),
    )
    .map(toSummary);
}

export function paginate(
  items: SessionSummary[],
  query: ListQuery,
): PaginatedSessionSummary {
  const start = (query.page - 1) * query.pageSize;
  return {
    items: items.slice(start, start + query.pageSize),
    total: items.length,
    page: query.page,
    page_size: query.pageSize,
    total_pages: items.length ? Math.ceil(items.length / query.pageSize) : 0,
  };
}

/** Newest first, as the backend orders both list endpoints. */
export function sortedSessions(): AdminSessionDetail[] {
  return [...mockState.listSessions()].sort((a, b) =>
    b.created_at.localeCompare(a.created_at),
  );
}

/**
 * The user route's projection: each conversation record is serialized only
 * when its own flag asks for it, and the internal `history` is dropped
 * outright — on that route it is not part of the response model at all.
 */
export function projectDetail(
  detail: AdminSessionDetail,
  request: Request,
): SessionDetail {
  const params = new URL(request.url).searchParams;
  const projected: AdminSessionDetail = {
    ...detail,
    chat_history:
      params.get("include_chat_history") === "true"
        ? (detail.chat_history ?? null)
        : null,
  };
  delete projected.history;
  return projected;
}

/** The admin route's projection: both records, each behind its own flag. */
export function projectAdminDetail(
  detail: AdminSessionDetail,
  request: Request,
): AdminSessionDetail {
  const params = new URL(request.url).searchParams;
  return {
    ...projectDetail(detail, request),
    history:
      params.get("include_history") === "true"
        ? (detail.history ?? null)
        : null,
  };
}

export const DEFAULT_MOCK_USER: UserMeResponse = {
  id: 1,
  email: "mock-user@example.com",
  display_name: "Mock User",
  operation_role: "devops",
  panel_role: "admin",
};

export const sessionHandlers = [
  authConfigHandler(DEFAULT_AUTH_CONFIG),

  http.get("/api/v1/users/me", () => HttpResponse.json(DEFAULT_MOCK_USER)),

  http.get("/api/v1/sessions/list", ({ request }) => {
    const query = readListQuery(request);
    return HttpResponse.json(
      paginate(filterSessions(sortedSessions(), query), query),
    );
  }),

  http.get("/api/v1/sessions", ({ request }) => {
    const id = new URL(request.url).searchParams.get("id") ?? "";
    const detail = mockState.getSession(id);
    if (!detail) {
      return HttpResponse.json(
        { detail: "Session not found" },
        { status: 404 },
      );
    }
    return HttpResponse.json(projectDetail(detail, request));
  }),

  http.get("/api/v1/admin/sessions/list", ({ request }) => {
    const query = readListQuery(request);
    return HttpResponse.json(
      paginate(filterSessions(sortedSessions(), query), query),
    );
  }),

  http.get("/api/v1/admin/sessions", ({ request }) => {
    const id = new URL(request.url).searchParams.get("id") ?? "";
    const detail = mockState.getSession(id);
    if (!detail) {
      return HttpResponse.json(
        { detail: "Session not found" },
        { status: 404 },
      );
    }
    return HttpResponse.json(projectAdminDetail(detail, request));
  }),
];
