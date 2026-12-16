// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useCallback } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { useSession } from "@/contexts/SessionContext";
import { useNotification } from "@/contexts/NotificationContext";
import { useSessionLoader } from "@/hooks/useSessionLoader";
import { useSwipeablePanel } from "@/hooks/useSwipeablePanel";
import { isImportSession, isMergeOnlySession } from "@/utils/session";
import { STRINGS } from "@/constants/strings";
import { AssistantAnimation } from "@/components/ui";
import { useHomeLayoutContext } from "../HomeLayout";
import ChatHistory from "../ChatHistory/ChatHistory";
import ResultPanel from "../ResultPanel/ResultPanel";
import PrApprovalView from "../PrApprovalView/PrApprovalView";
import type { TabId } from "../ResultPanel/ResultPanel";
import type { PrApprovalStep } from "@/types/ui";
import styles from "../HomeScreen.module.css";

const VALID_TABS: TabId[] = ["plan", "code", "report", "policy"];
const VALID_PR_STEPS: PrApprovalStep[] = ["initial", "confirming"];

function parsePrStep(view: string | null): PrApprovalStep | null {
  if (!view?.startsWith("pr-")) return null;
  const step = view.slice(3) as PrApprovalStep;
  return VALID_PR_STEPS.includes(step) ? step : "initial";
}

export default function ResultsRoute() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const { loading, error } = useSessionLoader(sessionId);
  const { wizard, handleContactTeam } = useHomeLayoutContext();
  const { session, prDetails, updatePrDetails } = useSession();
  const { showNotification } = useNotification();

  const [searchParams, setSearchParams] = useSearchParams();
  const rawTab = searchParams.get("tab") as TabId | null;
  const resultTab: TabId = rawTab && VALID_TABS.includes(rawTab) ? rawTab : "report";
  // A merged drift/import PR has nothing left to approve, so a hand-edited ?view=
  // must not reopen the flow and let the user merge twice.
  const isPrMerged = !!prDetails.merged;
  const prStep = isPrMerged ? null : parsePrStep(searchParams.get("view"));

  const handleTabChange = useCallback(
    (tab: TabId) => {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev);
        next.set("tab", tab);
        next.delete("detail");
        next.delete("resource");
        return next;
      });
    },
    [setSearchParams],
  );

  const handleResetToReport = useCallback(
    () => handleTabChange("report"),
    [handleTabChange],
  );

  const handlePrStepChange = useCallback(
    (step: PrApprovalStep) => {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev);
        next.set("view", `pr-${step}`);
        return next;
      }, { replace: true });
    },
    [setSearchParams],
  );

  const handleBackToResult = useCallback(() => {
    const currentStep = parsePrStep(searchParams.get("view"));
    if (currentStep) updatePrDetails({ lastPrStep: currentStep });
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      next.delete("view");
      return next;
    }, { replace: true });
  }, [searchParams, setSearchParams, updatePrDetails]);

  /**
   * Runs once `PrApprovalView` has merged the PR. For a drift session the merge
   * is the whole remediation, and an import is already in Terraform state, so
   * the flow ends here; only a generate session goes on to apply the plan.
   */
  const handlePrApproved = useCallback(() => {
    updatePrDetails({ merged: true });

    if (isMergeOnlySession(session)) {
      showNotification(
        "success",
        isImportSession(session)
          ? STRINGS.pr.importMergeSuccess
          : STRINGS.pr.mergeSuccess,
      );
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev);
        next.delete("view");
        return next;
      }, { replace: true });
      return;
    }

    wizard.applyAfterPr();
  }, [session, updatePrDetails, showNotification, setSearchParams, wizard]);

  const hasArtifacts = Boolean(session.code || session.terraform_report);
  const { isCompact, scrollRef, activePanel, scrollToPanel } = useSwipeablePanel();

  if (loading) return <div className={styles.leftSide}>Loading session…</div>;
  if (error) return <div className={styles.leftSide}>Error: {error}</div>;

  if (prStep) {
    const isApplyBlocked = !!session.is_blocked;
    return (
      <div className={`${styles.fullPage} ${styles.fullPageScroll}`}>
        <AssistantAnimation
          type={isApplyBlocked ? "error" : "standby"}
          size={isApplyBlocked ? 220 : 180}
        />
        <PrApprovalView
          step={prStep}
          onStepChange={handlePrStepChange}
          onApprove={handlePrApproved}
          onBackToReport={handleBackToResult}
          onContactTeam={handleContactTeam}
        />
      </div>
    );
  }

  if (!hasArtifacts) {
    return (
      <div className={`${styles.leftSide} ${styles.leftSideChat}`}>
        <div className={`${styles.chatFull} ${styles.chatCentered}`}>
          <ChatHistory
            onIterate={wizard.iterate}
            onResetToReport={handleResetToReport}
            hideActions
          />
        </div>
      </div>
    );
  }

  if (!isCompact) {
    return (
      <>
        <div className={`${styles.leftSide} ${styles.leftSideChat}`}>
          <div className={styles.chatFull}>
            <ChatHistory
              onIterate={wizard.iterate}
              onResetToReport={handleResetToReport}
              isSplitView
            />
          </div>
        </div>
        <div className={styles.resultSlider}>
          <ResultPanel tab={resultTab} onTabChange={handleTabChange} />
        </div>
      </>
    );
  }

  return (
    <>
      <div className={styles.panelToggle}>
        <button
          type="button"
          className={`${styles.panelToggleBtn} ${activePanel === "chat" ? styles.panelToggleBtnActive : ""}`}
          onClick={() => scrollToPanel("chat")}
        >
          Chat
        </button>
        <button
          type="button"
          className={`${styles.panelToggleBtn} ${activePanel === "results" ? styles.panelToggleBtnActive : ""}`}
          onClick={() => scrollToPanel("results")}
        >
          Report
        </button>
      </div>
      <div className={styles.splitScroll} ref={scrollRef}>
        <div className={styles.splitPane}>
          <div className={styles.chatFull}>
            <ChatHistory
              onIterate={wizard.iterate}
              onResetToReport={handleResetToReport}
              isSplitView
              hideViewReport
            />
          </div>
        </div>
        <div className={styles.splitPane}>
          <ResultPanel tab={resultTab} onTabChange={handleTabChange} />
        </div>
      </div>
    </>
  );
}
