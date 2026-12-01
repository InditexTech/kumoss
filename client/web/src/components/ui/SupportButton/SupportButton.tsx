// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useAuth } from "@/contexts/AuthContext";
import { useState, useEffect, useRef, useCallback } from "react";
import { ButtonBase, Tooltip } from "@mui/material";
import ChatBubbleOutlineIcon from "@mui/icons-material/ChatBubbleOutlineOutlined";
import { useSession } from "@/contexts/SessionContext";
import { useNotification } from "@/contexts/NotificationContext";
import { getSessionItem, setSessionItem } from "@/services";
import { getApiErrorMessage } from "@/services/api";
import { sendNotification } from "@/services/notifications/notification";
import { STRINGS } from "@/constants/strings";
import styles from "./SupportButton.module.css";

/** Whether the request came from the auto-trigger effect or a click. */
type SupportTrigger = "automatic" | "manual";

interface Props {
  message?: string;
  buttonText?: string;
  context?: Record<string, unknown>;
  autoTrigger?: boolean;
  variant?: "text" | "icon";
}

/**
 * "Contact team" entry point used from the results and PR views.
 *
 * Sends a `support.contact_team` notification through the core to the
 * notifications service. Only the session id travels: the core reads the
 * session's context and links itself, so the person answering in Slack
 * can act without asking the user for details — including whether the
 * session is blocked by a plan that deletes or recreates resources. The
 * only extra is what the browser alone knows: what triggered the request.
 * Recipients are chosen by the core from the signed-in user, not by this
 * component.
 */
function SupportButton({
  message,
  buttonText = STRINGS.support.buttonText,
  context = {},
  autoTrigger = false,
  variant = "text",
}: Props) {
  const { user } = useAuth();
  const { session, prDetails } = useSession();
  const { showNotification } = useNotification();
  const [isLoading, setIsLoading] = useState(false);
  const hasAutoTriggered = useRef(false);

  const handleSupportRequest = useCallback(async (trigger: SupportTrigger) => {
    setIsLoading(true);

    if (!user?.email) {
      alert(STRINGS.support.noEmailError);
      setIsLoading(false);
      return;
    }

    try {
      await sendNotification({
        kind: "support.contact_team",
        body: message ?? "The user asked for help with this session.",
        session_id: session.uuid ?? null,
        context: { ...context, trigger },
      });

      showNotification("success", STRINGS.support.groupCreated);
    } catch (error) {
      showNotification(
        "failure",
        `${STRINGS.support.sendFailed} ${getApiErrorMessage(error)}`,
      );
    } finally {
      setIsLoading(false);
    }
  }, [user, session.uuid, context, message, showNotification]);

  useEffect(() => {
    const notificationKey = `kumossai_notification_sent_${session.uuid}_${prDetails.url || "no_pr"}`;
    const alreadySent = getSessionItem(notificationKey) === "true";

    if (autoTrigger && !hasAutoTriggered.current && !alreadySent && user) {
      hasAutoTriggered.current = true;
      setSessionItem(notificationKey, "true");
      handleSupportRequest("automatic");
    }
  }, [
    autoTrigger,
    user,
    session.uuid,
    prDetails.url,
    handleSupportRequest,
  ]);

  if (variant === "icon") {
    return (
      <Tooltip
        title={
          isLoading
            ? STRINGS.support.creatingNotification
            : STRINGS.support.tooltip
        }
        arrow
      >
        <span style={{ display: "inline-flex" }}>
          <ButtonBase
            onClick={() => handleSupportRequest("manual")}
            disabled={isLoading}
            className={styles.iconVariant}
            aria-label="Contact support"
          >
            <ChatBubbleOutlineIcon className={styles.iconVariantIcon} />
          </ButtonBase>
        </span>
      </Tooltip>
    );
  }

  return (
    <div className={styles.supportContainer}>
      <Tooltip
        title={
          isLoading
            ? STRINGS.support.creatingNotification
            : STRINGS.support.tooltip
        }
        arrow
      >
        <span style={{ display: "inline-flex" }}>
          <button
            className={styles.supportButton}
            onClick={() => handleSupportRequest("manual")}
            disabled={isLoading}
          >
            <span className={styles.text}>
              {isLoading ? STRINGS.support.creatingButton : buttonText}
            </span>
          </button>
        </span>
      </Tooltip>
    </div>
  );
}

export default SupportButton;
