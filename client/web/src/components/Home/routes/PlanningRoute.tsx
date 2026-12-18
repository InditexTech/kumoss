// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { Navigate, useLocation, useParams } from "react-router-dom";
import { useSessionProgress } from "@/hooks/useSessionProgress";
import { useWizardTerraform } from "@/hooks/useWizardTerraform";
import PipelineSteps from "../PipelineSteps/PipelineSteps";
import { useHomeLayoutContext } from "../HomeLayout";
import styles from "../HomeScreen.module.css";

/** Navigation state the wizard hands over when it starts a run. */
export interface PlanningLocationState {
  isApply?: boolean;
}

/**
 * Watches the run of the session in the URL. Owning the watch here, keyed
 * on the URL rather than on whoever started the run, is what lets a reload,
 * a second tab or a return visit pick a run up where it is.
 */
function SessionProgress({ sessionId }: Readonly<{ sessionId: string }>) {
  const { state } = useLocation() as { state: PlanningLocationState | null };
  const { handleOutcome } = useWizardTerraform();
  useSessionProgress(sessionId, {
    isApply: state?.isApply,
    onOutcome: handleOutcome,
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
