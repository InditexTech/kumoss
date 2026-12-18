// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import type { Mock } from "vitest";
import { renderHook, act } from "@testing-library/react";
import { createWrapper } from "@/test/render";
import { useAssistantMsg } from "@/contexts/AssistantMsgContext";
import { ApiError } from "@/services/api";
import { PHASE } from "@/types/ui";
import type { SseConnection } from "@/services/core/events";
import type { SessionOutcome } from "@/services/workflows/session_outcome";
import {
  useSessionProgress,
  OUTCOME_SETTLE_DELAY_MS,
  RECONNECT_BASE_MS,
  SSE_INACTIVITY_TIMEOUT_MS,
} from "./useSessionProgress";

// ─── Mocks ────────────────────────────────────────────────────

type MockSse = SseConnection & { close: Mock<() => void> };
const streams: MockSse[] = [];
const mockSubscribe = vi.fn((_id: string): SseConnection => {
  const s: MockSse = { onmessage: null, onerror: null, close: vi.fn<() => void>() };
  streams.push(s);
  return s;
});
const lastStream = () => streams[streams.length - 1];

const mockGetSessionDetail = vi.fn<(id: string) => Promise<unknown>>();
const mockResolveOutcome = vi.fn<(id: string) => Promise<SessionOutcome>>();
const mockNotifyIfHidden = vi.fn();

vi.mock("@/services/core/events", () => ({
  subscribeToSession: (id: string) => mockSubscribe(id),
}));
vi.mock("@/services/core/sessions", () => ({
  getSessionDetail: (id: string) => mockGetSessionDetail(id),
}));
vi.mock("@/services/workflows/session_outcome", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/workflows/session_outcome")>()),
  resolveSessionOutcome: (id: string) => mockResolveOutcome(id),
}));
vi.mock("@/hooks/useBrowserNotification", () => ({
  useBrowserNotification: () => ({ notifyIfHidden: mockNotifyIfHidden }),
}));

// ─── Helpers ──────────────────────────────────────────────────

function detail(current_status: string, roundStatuses: string[] = ["started"]) {
  return {
    uuid: "sess-1",
    current_status,
    rounds: [{ statuses: roundStatuses.map((status) => ({ status })) }],
  };
}

const RESULTS = {
  kind: "results",
  detail: { uuid: "sess-1", is_blocked: false },
} as unknown as SessionOutcome;

function send(stream: SseConnection, status_msg: string, message = "") {
  act(() => {
    stream.onmessage?.({ data: JSON.stringify({ status_msg, detail: { message } }) });
  });
}

/** Run timers and the promise callbacks they unblock. */
async function flush(ms = 0) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
}

function watch(opts: { isApply?: boolean } = {}) {
  const onOutcome = vi.fn<(o: SessionOutcome) => void>();
  const onUnavailable = vi.fn<(message: string) => void>();
  const onSession = vi.fn<(detail: unknown) => void>();
  const wrapper = createWrapper({ withAssistantMsg: true });
  const hook = renderHook(
    ({ id }) => {
      useSessionProgress(id, { ...opts, onOutcome, onUnavailable, onSession });
      return useAssistantMsg().assistantMsgState;
    },
    { wrapper, initialProps: { id: "sess-1" } },
  );
  return { ...hook, onOutcome, onUnavailable, onSession };
}

// ─── Tests ────────────────────────────────────────────────────

describe("useSessionProgress", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    streams.length = 0;
    mockGetSessionDetail.mockResolvedValue(detail("generating"));
    mockResolveOutcome.mockResolvedValue(RESULTS);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("syncs with the server, then streams a run in progress", async () => {
    const { result } = watch();
    await flush();

    expect(mockGetSessionDetail).toHaveBeenCalledWith("sess-1");
    expect(mockSubscribe).toHaveBeenCalledWith("sess-1");

    send(lastStream(), "GENERATING", "Writing main.tf");
    expect(result.current).toMatchObject({
      pipelineStep: PHASE.RUNNING,
      sseStatus: "GENERATING",
      msg: "Writing main.tf",
    });
  });

  it("opens on a clean checklist, not the previous run's", async () => {
    const { result, rerender } = watch();
    await flush();
    send(lastStream(), "REPORT", "Writing the report");
    expect(result.current.pipelineStep).toBe(PHASE.REPORT);

    rerender({ id: "sess-2" });

    expect(result.current).toMatchObject({
      pipelineStep: PHASE.INIT, sseStatus: "", msg: "",
    });
  });

  it("resolves a run that already ended without streaming (reload after the end)", async () => {
    mockGetSessionDetail.mockResolvedValue(detail("completed", ["started", "completed"]));
    const { onOutcome } = watch();
    await flush();

    expect(mockSubscribe).not.toHaveBeenCalled();
    await flush(OUTCOME_SETTLE_DELAY_MS);
    expect(mockResolveOutcome).toHaveBeenCalledWith("sess-1");
    expect(onOutcome).toHaveBeenCalledWith(RESULTS);
  });

  it("COMPLETED closes the stream and hands the resolved outcome over", async () => {
    const { onOutcome, result } = watch();
    await flush();
    const stream = lastStream();

    send(stream, "COMPLETED");
    expect(stream.close).toHaveBeenCalled();
    expect(onOutcome).not.toHaveBeenCalled();

    await flush(OUTCOME_SETTLE_DELAY_MS);
    expect(onOutcome).toHaveBeenCalledWith(RESULTS);
    expect(result.current.pipelineStep).toBe(PHASE.COMPLETE);
    expect(mockNotifyIfHidden).toHaveBeenCalledWith(
      "Pipeline completed", expect.anything(),
    );
  });

  it("a results-load failure still settles, as a failure", async () => {
    mockResolveOutcome.mockRejectedValue(new Error("boom"));
    const { onOutcome } = watch();
    await flush();

    send(lastStream(), "COMPLETED");
    await flush(OUTCOME_SETTLE_DELAY_MS);

    expect(onOutcome).toHaveBeenCalledWith(expect.objectContaining({ kind: "failed" }));
  });

  it("FAILED hands a failed outcome over with the server's message", async () => {
    const { onOutcome } = watch();
    await flush();
    const stream = lastStream();

    send(stream, "FAILED", "terraform init failed");

    expect(stream.close).toHaveBeenCalled();
    expect(onOutcome).toHaveBeenCalledWith({
      kind: "failed", detail: null, message: "terraform init failed",
    });
  });

  it("never gives up on a run in progress: each dropped stream re-syncs and reconnects", async () => {
    const { onOutcome } = watch();
    await flush();

    for (let i = 0; i < 5; i++) {
      act(() => { lastStream().onerror?.(); });
      await flush(RECONNECT_BASE_MS * 2 ** i);
    }

    expect(mockSubscribe).toHaveBeenCalledTimes(6);
    expect(mockGetSessionDetail).toHaveBeenCalledTimes(6);
    expect(onOutcome).not.toHaveBeenCalled();
  });

  it("a status received resets the backoff", async () => {
    watch();
    await flush();

    act(() => { lastStream().onerror?.(); });
    await flush(RECONNECT_BASE_MS);
    expect(mockSubscribe).toHaveBeenCalledTimes(2);

    // Without the reset this second drop would wait twice as long.
    send(lastStream(), "GENERATING");
    act(() => { lastStream().onerror?.(); });
    await flush(RECONNECT_BASE_MS);
    expect(mockSubscribe).toHaveBeenCalledTimes(3);
  });

  it("a dropped stream whose run ended meanwhile resolves instead of reconnecting", async () => {
    const { onOutcome } = watch();
    await flush();

    mockGetSessionDetail.mockResolvedValue(detail("completed", ["started", "completed"]));
    act(() => { lastStream().onerror?.(); });
    await flush(OUTCOME_SETTLE_DELAY_MS);

    expect(mockSubscribe).toHaveBeenCalledTimes(1);
    expect(onOutcome).toHaveBeenCalledWith(RESULTS);
  });

  it("a silent stream (e.g. after the laptop slept) is replaced", async () => {
    watch();
    await flush();
    const stale = lastStream();

    await flush(SSE_INACTIVITY_TIMEOUT_MS + RECONNECT_BASE_MS);

    expect(stale.close).toHaveBeenCalled();
    expect(mockSubscribe).toHaveBeenCalledTimes(2);
  });

  it("keeps the stream while statuses keep arriving", async () => {
    watch();
    await flush();

    for (let i = 0; i < 4; i++) {
      await flush(SSE_INACTIVITY_TIMEOUT_MS / 2);
      send(lastStream(), "GENERATING");
    }

    expect(mockSubscribe).toHaveBeenCalledTimes(1);
  });

  it("retries the sync while the server is unreachable, and at once when back online", async () => {
    mockGetSessionDetail.mockRejectedValue(new TypeError("Failed to fetch"));
    watch();
    await flush();
    await flush(RECONNECT_BASE_MS);
    expect(mockGetSessionDetail).toHaveBeenCalledTimes(2);
    expect(mockSubscribe).not.toHaveBeenCalled();

    mockGetSessionDetail.mockResolvedValue(detail("generating"));
    act(() => { window.dispatchEvent(new Event("online")); });
    await flush();

    expect(mockSubscribe).toHaveBeenCalledTimes(1);
  });

  it("hands the server's view of the session over on every sync", async () => {
    const { onSession } = watch();
    await flush();

    expect(onSession).toHaveBeenCalledWith(expect.objectContaining({ uuid: "sess-1" }));
  });

  it.each([400, 404, 422])(
    "a session that can't exist (%i) is unavailable, not a failed run, and is not retried",
    async (status) => {
      mockGetSessionDetail.mockRejectedValue(new ApiError(status, { detail: "nope" }));
      const { onOutcome, onUnavailable } = watch();
      await flush();
      await flush(RECONNECT_BASE_MS * 4);

      expect(mockGetSessionDetail).toHaveBeenCalledTimes(1);
      expect(mockSubscribe).not.toHaveBeenCalled();
      expect(onOutcome).not.toHaveBeenCalled();
      expect(onUnavailable).toHaveBeenCalledWith("Session not found");
    },
  );

  it("a forbidden session is unavailable with the server's reason", async () => {
    mockGetSessionDetail.mockRejectedValue(new ApiError(403, { detail: "Not your session" }));
    const { onUnavailable } = watch();
    await flush();

    expect(onUnavailable).toHaveBeenCalledWith("Not your session");
  });

  it("coming back to the tab re-syncs a live stream that may have died meanwhile", async () => {
    watch();
    await flush();
    const live = lastStream();

    act(() => { window.dispatchEvent(new Event("online")); });
    await flush();

    expect(live.close).toHaveBeenCalled();
    expect(mockGetSessionDetail).toHaveBeenCalledTimes(2);
    expect(mockSubscribe).toHaveBeenCalledTimes(2);
  });

  it("leaving closes the stream and stops watching; the run carries on server-side", async () => {
    const { unmount } = watch();
    await flush();
    const stream = lastStream();

    unmount();
    await flush(SSE_INACTIVITY_TIMEOUT_MS * 2);

    expect(stream.close).toHaveBeenCalled();
    expect(mockSubscribe).toHaveBeenCalledTimes(1);
  });

  it("following another session drops the first one's stream", async () => {
    const { rerender } = watch();
    await flush();
    const first = lastStream();

    rerender({ id: "sess-2" });
    await flush();

    expect(first.close).toHaveBeenCalled();
    expect(mockSubscribe).toHaveBeenLastCalledWith("sess-2");
  });

  describe("apply runs", () => {
    it("trusts the starter's word that this is an apply", async () => {
      const { result } = watch({ isApply: true });
      expect(result.current.isApplyMode).toBe(true);
    });

    it("detects an apply from the session (reload, second tab)", async () => {
      mockGetSessionDetail.mockResolvedValue(detail("report", ["started", "apply", "report"]));
      const { result } = watch();
      await flush();

      expect(result.current.isApplyMode).toBe(true);
    });

    it("detects an apply whose APPLY status fell between two polls", async () => {
      const { result } = watch();
      await flush();
      expect(result.current.isApplyMode).toBe(false);

      mockGetSessionDetail.mockResolvedValue(detail("report", ["started", "apply", "report"]));
      send(lastStream(), "REPORT", "Summarising the apply");
      await flush();

      expect(result.current.isApplyMode).toBe(true);
    });

    it("checks the round history only once", async () => {
      watch();
      await flush();

      send(lastStream(), "REPORT");
      send(lastStream(), "REPORT");
      await flush();

      expect(mockGetSessionDetail).toHaveBeenCalledTimes(2);
    });

    it("detects an apply from the stream", async () => {
      const { result } = watch();
      await flush();
      expect(result.current.isApplyMode).toBe(false);

      send(lastStream(), "APPLY");
      expect(result.current.isApplyMode).toBe(true);
    });
  });
});
