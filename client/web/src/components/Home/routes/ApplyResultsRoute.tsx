// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useParams } from "react-router-dom";
import { useSessionLoader } from "@/hooks/useSessionLoader";
import { useSwipeablePanel } from "@/hooks/useSwipeablePanel";
import { useHomeLayoutContext } from "../HomeLayout";
import ChatHistory from "../ChatHistory/ChatHistory";
import ApplyResultView from "../ApplyResultView/ApplyResultView";
import styles from "../HomeScreen.module.css";

export default function ApplyResultsRoute() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const { loading, error } = useSessionLoader(sessionId);
  const { wizard } = useHomeLayoutContext();
  const { isCompact, scrollRef, activePanel, scrollToPanel } =
    useSwipeablePanel();

  if (loading) return <div className={styles.leftSide}>Loading session…</div>;
  if (error) return <div className={styles.leftSide}>Error: {error}</div>;

  if (!isCompact) {
    return (
      <>
        <div className={`${styles.leftSide} ${styles.leftSideChat}`}>
          <div className={styles.chatFull}>
            <ChatHistory
              onIterate={wizard.iterate}
              onResetToReport={() => {}}
              isApplyResult
              isSplitView
            />
          </div>
        </div>
        <div className={styles.resultSlider}>
          <ApplyResultView />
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
              onResetToReport={() => {}}
              isApplyResult
              isSplitView
            />
          </div>
        </div>
        <div className={styles.splitPane}>
          <ApplyResultView />
        </div>
      </div>
    </>
  );
}
