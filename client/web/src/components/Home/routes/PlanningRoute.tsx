// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useCallback } from "react";
import { Navigate, useLocation, useNavigate, useParams } from "react-router-dom";
import { useSessionProgress } from "@/hooks/useSessionProgress";
import { useWizardTerraform } from "@/hooks/useWizardTerraform";
import { useSession } from "@/contexts/SessionContext";
import { useMode } from "@/contexts/ModeContext";
import { useNotification } from "@/contexts/NotificationContext";
import {
  findSessionPr,
  type SessionOutcome,
} from "@/services/workflows/session_outcome";
import { MODE, type Mode } from "@/types/ui";
import type { SessionDetail } from "@/types/api";
import PipelineSteps from "../PipelineSteps/PipelineSteps";
import { useHomeLayoutContext } from "../HomeLayout";
import styles from "../HomeScreen.module.css";

/** Navigation state the wizard hands over when it starts a run. */
export interface PlanningLocationState {
  isApply?: boolean;
}

/**
 * The mode a session's operation runs in. The current mode is kept when it
 * is the same family (a partial drift stays partial), since the operation
 * alone cannot tell full from partial.
 */
export function modeForOperation(operation: string, current: Mode): Mode {
  if (operation === "drift") {
    return current === MODE.PARTIAL_DRIFT ? current : MODE.DRIFT;
  }
  if (operation === "import") {
    return current === MODE.PARTIAL_IMPORT ? current : MODE.IMPORT;
  }
  return MODE.GENERATE;
}

/**
 * Watches the run of the session in the URL. Owning the watch here, keyed
 * on the URL rather than on whoever started the run, is what lets a reload,
 * a second tab or a return visit pick a run up where it is.
 */
function SessionProgress({ sessionId }: Readonly<{ sessionId: string }>) {
  const { state } = useLocation() as { state: PlanningLocationState | null };
  const navigate = useNavigate();
  const { handleOutcome } = useWizardTerraform();
  const { session, updatePrDetails } = useSession();
  const { mode, setMode } = useMode();
  const { showNotification } = useNotification();
  // Whether this tab's session state already belongs to the watched
  // session (it started or iterated it) or to another one / none at all.
  const ownsSession = session.uuid === sessionId;

  const onOutcome = useCallback(
    (outcome: SessionOutcome) => {
      if (!ownsSession) {
        if (outcome.kind === "failed") {
          // Nothing of the watched session is loaded here: don't mark
          // or route to whichever session the tab held before.
          showNotification("failure", outcome.message);
          void navigate("/home", { replace: true });
          return;
        }
        // PR state is in-memory only; rebuild it as the results loader
        // would, since it skips loading a session already in context.
        const pr = findSessionPr(outcome.detail);
        updatePrDetails({
          number: pr?.number,
          url: pr?.url,
          merged: undefined,
          lastPrStep: undefined,
        });
      }
      handleOutcome(outcome);
    },
    [ownsSession, handleOutcome, updatePrDetails, showNotification, navigate],
  );

  const onUnavailable = useCallback(
    (message: string) => {
      showNotification("failure", message);
      void navigate("/home", { replace: true });
    },
    [showNotification, navigate],
  );

  // After a reload or in a new tab the mode is the default: follow the
  // session's, for the checklist and for the follow-up call it allows.
  const onSession = useCallback(
    (detail: SessionDetail) => {
      const target = modeForOperation(detail.operation, mode);
      if (target !== mode) setMode(target);
    },
    [mode, setMode],
  );

  useSessionProgress(sessionId, {
    isApply: state?.isApply,
    onOutcome,
    onUnavailable,
    onSession,
  });
  return <PipelineSteps />;
}

/**
 * /home/planning with no session yet: the run is being started. Once the
 * backend accepts it, move on to the session's own URL (replacing this
 * entry, so Back skips it). With nothing being started — a reload
 * mid-request, a stale link — there is nothing to show here.
 */
function StartingRun() {
  const { wizard } = useHomeLayoutContext();
  const terraform = wizard.terraformState;
  if (terraform.status === "started") {
    const state: PlanningLocationState = { isApply: terraform.isApply };
    return (
      <Navigate
        to={`/home/planning/${terraform.sessionId}`}
        replace
        state={state}
      />
    );
  }
  if (terraform.status !== "loading") return <Navigate to="/home" replace />;
  return <PipelineSteps />;
}

export default function PlanningRoute() {
  const { sessionId } = useParams<{ sessionId: string }>();
  return (
    <div className={`${styles.fullPage} ${styles.fullPageScroll}`}>
      {sessionId ? (
        <SessionProgress key={sessionId} sessionId={sessionId} />
      ) : (
        <StartingRun />
      )}
    </div>
  );
}
