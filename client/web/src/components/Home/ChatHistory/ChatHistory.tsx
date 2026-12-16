// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useRef, useEffect, useCallback, useState } from "react";
import ArrowUpwardIcon from "@mui/icons-material/ArrowUpward";
import { useSession } from "@/contexts/SessionContext";
import { STRINGS } from "@/constants/strings";
import { CLOSED_STATUSES } from "@/types/api";
import ChatMessage from "./ChatMessage";
import ChatActionBar from "./ChatActionBar";
import styles from "./ChatHistory.module.css";

interface ChatHistoryProps {
  onIterate: (query: string) => void;
  onResetToReport: () => void;
  disabled?: boolean;
  isApplyResult?: boolean;
  isSplitView?: boolean;
  /** Hide the View Report / Create PR bar (no artifacts to act on). */
  hideActions?: boolean;
  /** Hide the "View Report" button (the report panel is not visible). */
  hideViewReport?: boolean;
}

export default function ChatHistory({ onIterate, onResetToReport, disabled, isApplyResult, isSplitView, hideActions, hideViewReport }: ChatHistoryProps) {
  const { session } = useSession();
  // The backend refuses any new round on a failed or applied session (409),
  // so a follow-up could never start.
  const closed =
    !!session.current_status && CLOSED_STATUSES.includes(session.current_status);
  const iterateDisabled = disabled || closed;
  const messages = session.history ?? [];
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const [hasText, setHasText] = useState(false);

  useEffect(() => {
    requestAnimationFrame(() => {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    });
  }, [messages.length]);

  const handleSubmit = useCallback(() => {
    const value = inputRef.current?.value.trim();
    if (!value) return;
    inputRef.current!.value = "";
    setHasText(false);
    onIterate(value);
  }, [onIterate]);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLInputElement>) => {
      if (e.key === "Enter") handleSubmit();
    },
    [handleSubmit],
  );

  return (
    <div className={styles.container}>
      <div className={`${styles.messageList} ${isSplitView ? styles.messageListSplit : ""}`}>
        <div className={styles.spacer} />
        {messages.map((entry, i) => (
          <ChatMessage key={`${entry.role}-${i}`} role={entry.role} content={entry.content} />
        ))}
        <div ref={bottomRef} />
      </div>

      {!hideActions && (
        <ChatActionBar onResetToReport={onResetToReport} disabled={disabled} isApplyResult={isApplyResult} hideViewReport={hideViewReport} />
      )}

      <div className={styles.inputBar}>
        <input
          ref={inputRef}
          type="text"
          id="chat-follow-up"
          name="chat-follow-up"
          autoComplete="off"
          className={styles.input}
          placeholder={
            iterateDisabled && !disabled
              ? session.current_status === "applied"
                ? STRINGS.chat.followUpAppliedPlaceholder
                : STRINGS.chat.followUpDisabledPlaceholder
              : STRINGS.chat.followUpPlaceholder
          }
          onKeyDown={handleKeyDown}
          onChange={(e) => setHasText(e.target.value.trim().length > 0)}
          maxLength={500}
          disabled={iterateDisabled}
          aria-label="Follow-up question"
        />
        <button
          className={styles.sendBtn}
          onClick={handleSubmit}
          disabled={iterateDisabled || !hasText}
          aria-label="Send message"
        >
          <ArrowUpwardIcon fontSize="small" />
        </button>
      </div>
    </div>
  );
}
