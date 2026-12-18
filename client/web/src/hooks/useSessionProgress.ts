// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

/**
 * HOOK: useSessionProgress
 *
 * Watches the run of the session named by the URL (/home/planning/:sessionId)
 * until its round ends, then hands the resolved outcome over.
 *
 * Nothing here depends on having started the run: the server is the source
 * of truth, so a reload, a second tab or a return visit all take the same
 * path — sync with the server, then stream. The SSE endpoint re-emits the
 * session's latest status every ~5s, so reconnecting at any point loses
 * nothing. The watcher never gives up on a run that is still in progress:
 * a dropped or silent stream triggers a re-sync and a reconnect (with
 * backoff), and coming back to the tab or the network reconnects at once.
 */

import { useEffect, useRef } from "react";
import { subscribeToSession, type SseConnection } from "@/services/core/events";
import { getSessionDetail } from "@/services/core/sessions";
import {
  isApplyRound,
  resolveSessionOutcome,
  type SessionOutcome,
} from "@/services/workflows/session_outcome";
import { useAssistantMsg } from "@/contexts/AssistantMsgContext";
import { useBrowserNotification } from "@/hooks/useBrowserNotification";
import { ApiError } from "@/services/api";
import { STRINGS } from "@/constants/strings";
import { PHASE, EVENT_STATUS } from "@/types/ui";
import type { SessionDetail, SessionEventData, SessionStatus } from "@/types/api";

/** The server sends a status every ~5s: this much silence means a dead stream. */
export const SSE_INACTIVITY_TIMEOUT_MS = 30_000;
export const RECONNECT_BASE_MS = 2_000;
export const RECONNECT_MAX_MS = 30_000;
/** Artifacts land shortly after the terminal status: give them a moment. */
export const OUTCOME_SETTLE_DELAY_MS = 2_000;

const TERMINAL: readonly SessionStatus[] = [
  "completed",
  "uncompleted",
  "applied",
  "failed",
];

export function mapStatusToPhase(statusMsg: string) {
  switch (statusMsg) {
    case "STARTED":
    case "FILTERING":
      return PHASE.INIT;
    case "GENERATING":
    case "RECONCILING":
    case "VALIDATING":
    case "APPLY":
      return PHASE.RUNNING;
    case "REPORT":
      return PHASE.REPORT;
    case "COMPLETED":
    case "UNCOMPLETED":
    case "APPLIED":
      return PHASE.COMPLETE;
    default:
      return null;
  }
}

/** Wait before the next try after `attempt` consecutive failures. */
function backoff(attempt: number): number {
  if (attempt === 0) return 0;
  return Math.min(RECONNECT_BASE_MS * 2 ** (attempt - 1), RECONNECT_MAX_MS);
}

/** Lookup answers that no retry can turn into a session. */
const UNAVAILABLE_STATUSES = [400, 403, 404, 422];

interface Options {
  /** Known up front when this tab started an apply; otherwise detected. */
  isApply?: boolean;
  /** The watched round has ended: its outcome, failures included. */
  onOutcome: (outcome: SessionOutcome) => void;
  /** The session cannot be watched (unknown, forbidden, malformed id). */
  onUnavailable: (message: string) => void;
  /** The server's view of the session, on every successful sync. */
  onSession?: (detail: SessionDetail) => void;
}

export function useSessionProgress(
  sessionId: string,
  { isApply = false, onOutcome, onUnavailable, onSession }: Options,
): void {
  const { setAssistantMsgState } = useAssistantMsg();
  const { notifyIfHidden } = useBrowserNotification();

  // Read through refs so the watcher restarts only when the session changes.
  const onOutcomeRef = useRef(onOutcome);
  const onUnavailableRef = useRef(onUnavailable);
  const onSessionRef = useRef(onSession);
  const notifyRef = useRef(notifyIfHidden);
  const isApplyRef = useRef(isApply);
  useEffect(() => {
    onOutcomeRef.current = onOutcome;
    onUnavailableRef.current = onUnavailable;
    onSessionRef.current = onSession;
    notifyRef.current = notifyIfHidden;
  });

  useEffect(() => {
    let disposed = false;
    // Set once the round has ended: from then on nothing reconnects.
    let done = false;
    let stream: SseConnection | null = null;
    let inactivityTimer: ReturnType<typeof setTimeout> | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    // Whether the watched round is known to be an apply.
    let applyKnown = isApplyRef.current;
    // Consecutive failures (dropped or silent stream, failed sync); any
    // received status resets it. Sets the wait before the next try.
    let attempt = 0;

    const stopped = () => disposed || done;

    const closeStream = () => {
      stream?.close();
      stream = null;
      if (inactivityTimer !== null) clearTimeout(inactivityTimer);
      inactivityTimer = null;
    };

    const clearRetry = () => {
      if (retryTimer !== null) clearTimeout(retryTimer);
      retryTimer = null;
    };

    const schedule = (fn: () => void) => {
      clearRetry();
      retryTimer = setTimeout(() => {
        retryTimer = null;
        fn();
      }, backoff(attempt));
    };

    const settle = (outcome: SessionOutcome) => {
      if (disposed) return;
      const notify = notifyRef.current;

      if (outcome.kind === "failed") {
        setAssistantMsgState((prev) => ({
          ...prev,
          pipelineStep: PHASE.COMPLETE,
          sseStatus: EVENT_STATUS.FAILED,
          msg: outcome.message,
        }));
        notify("Pipeline failed", { body: outcome.message });
      } else {
        setAssistantMsgState((prev) => ({
          ...prev,
          pipelineStep: PHASE.COMPLETE,
        }));
        if (outcome.kind === "rejected") {
          notify("Request rejected", { body: outcome.rationale });
        } else {
          notify("Pipeline completed", {
            body: "Your infrastructure changes are ready for review.",
          });
          if (outcome.detail.is_blocked) {
            notify("Session blocked", {
              body: "The proposed changes need a specialist review before they can be applied.",
              tag: "kumoss-session-blocked",
            });
          }
        }
      }

      onOutcomeRef.current(outcome);
    };

    const fail = (message: string) => {
      done = true;
      closeStream();
      clearRetry();
      settle({ kind: "failed", detail: null, message });
    };

    /** Not a run that failed: there is no run this page can watch. */
    const unavailable = (message: string) => {
      done = true;
      closeStream();
      clearRetry();
      if (!disposed) onUnavailableRef.current(message);
    };

    const markApply = () => {
      applyKnown = true;
      setAssistantMsgState((prev) => ({ ...prev, isApplyMode: true }));
    };

    /** An apply's APPLY status can fall between two polls: past it,
     *  ask the round history once instead of trusting the stream. */
    const checkApplyRound = () => {
      getSessionDetail(sessionId)
        .then((detail) => {
          const latest = detail.rounds[detail.rounds.length - 1];
          if (!disposed && latest && isApplyRound(latest)) markApply();
        })
        .catch(() => {});
    };

    /** The round is over: rebuild its outcome from the session. */
    const finish = () => {
      done = true;
      closeStream();
      clearRetry();
      setTimeout(() => {
        if (disposed) return;
        resolveSessionOutcome(sessionId)
          .then(settle)
          .catch(() => settle({
            kind: "failed",
            detail: null,
            message: STRINGS.planning.resultsLoadError,
          }));
      }, OUTCOME_SETTLE_DELAY_MS);
    };

    const armInactivity = () => {
      if (inactivityTimer !== null) clearTimeout(inactivityTimer);
      inactivityTimer = setTimeout(() => {
        inactivityTimer = null;
        attempt++;
        void sync();
      }, SSE_INACTIVITY_TIMEOUT_MS);
    };

    const onMessage = (event: { data: string }) => {
      if (stopped()) return;
      attempt = 0;
      armInactivity();

      let data: SessionEventData;
      try {
        data = JSON.parse(event.data);
      } catch (err) {
        console.error("SSE parse error:", err);
        return;
      }

      const phase = mapStatusToPhase(data.status_msg);
      if (phase) {
        setAssistantMsgState((prev) => ({
          ...prev,
          pipelineStep: phase,
          sseStatus: data.status_msg,
          msg: data.detail.message || prev.msg,
        }));
      }

      if (!applyKnown) {
        if (data.status_msg === EVENT_STATUS.APPLY) {
          markApply();
        } else if (
          data.status_msg === EVENT_STATUS.REPORT ||
          data.status_msg === EVENT_STATUS.APPLIED
        ) {
          applyKnown = true; // checked once; the answer can't change
          checkApplyRound();
        }
      }

      switch (data.status_msg) {
        case EVENT_STATUS.COMPLETED:
        case EVENT_STATUS.UNCOMPLETED:
        case EVENT_STATUS.APPLIED:
          finish();
          break;
        case EVENT_STATUS.FAILED:
          fail(data.detail.message || "Process failed");
          break;
      }
    };

    const connect = () => {
      if (stopped()) return;
      closeStream();
      const es = subscribeToSession(sessionId);
      stream = es;
      armInactivity();
      es.onmessage = onMessage;
      es.onerror = () => {
        if (stream !== es) return;
        attempt++;
        void sync();
      };
    };

    /**
     * Ask the server where the run is, then act on it: stream a run in
     * progress, resolve one that has ended. Used to start, and to recover
     * whenever the stream drops or goes silent.
     */
    const sync = async () => {
      if (stopped()) return;
      closeStream();
      clearRetry();

      let detail;
      try {
        detail = await getSessionDetail(sessionId);
      } catch (err) {
        if (stopped()) return;
        if (err instanceof ApiError && UNAVAILABLE_STATUSES.includes(err.status)) {
          unavailable(
            err.status === 403
              ? (err.detail ?? err.message)
              : STRINGS.admin.sessionNotFound,
          );
        } else {
          // Offline, a 5xx, an expired token being renewed: try again.
          attempt++;
          schedule(() => void sync());
        }
        return;
      }
      if (stopped()) return;

      onSessionRef.current?.(detail);
      const latest = detail.rounds[detail.rounds.length - 1];
      if (latest && isApplyRound(latest)) markApply();

      if (TERMINAL.includes(detail.current_status)) {
        finish();
      } else {
        schedule(connect);
      }
    };

    /** Back on the tab or the network: don't wait out a pending backoff,
     *  nor the inactivity timeout of a stream that may have died meanwhile.
     *  A sync in flight has neither, so it is not started twice. */
    const wake = () => {
      if (stopped() || (retryTimer === null && stream === null)) return;
      if (document.visibilityState === "hidden") return;
      attempt = 0;
      clearRetry();
      void sync();
    };

    setAssistantMsgState((prev) => ({
      ...prev,
      pipelineStep: PHASE.INIT,
      sseStatus: "",
      msg: "",
      isApplyMode: isApplyRef.current,
    }));
    void sync();

    document.addEventListener("visibilitychange", wake);
    window.addEventListener("online", wake);

    return () => {
      disposed = true;
      closeStream();
      clearRetry();
      document.removeEventListener("visibilitychange", wake);
      window.removeEventListener("online", wake);
    };
  }, [sessionId, setAssistantMsgState]);
}
