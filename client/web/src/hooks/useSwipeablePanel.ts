// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useRef, useState, useEffect, useCallback } from "react";
import { useBreakpoint } from "./useBreakpoint";

export type PanelId = "results" | "chat";

export function useSwipeablePanel() {
  const { isMobile, isTablet } = useBreakpoint();
  const isCompact = isMobile || isTablet;
  const scrollRef = useRef<HTMLDivElement>(null);
  const [activePanel, setActivePanel] = useState<PanelId>("results");

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !isCompact) return;
    el.scrollLeft = el.scrollWidth / 2;

    let rafId = 0;
    const syncActive = () => {
      const paneWidth = el.clientWidth;
      if (paneWidth === 0) return;
      setActivePanel(el.scrollLeft < paneWidth * 0.5 ? "chat" : "results");
    };
    const handleScroll = () => {
      cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(syncActive);
    };
    el.addEventListener("scroll", handleScroll, { passive: true });
    return () => {
      el.removeEventListener("scroll", handleScroll);
      cancelAnimationFrame(rafId);
    };
  }, [isCompact]);

  const scrollToPanel = useCallback((panel: PanelId) => {
    const el = scrollRef.current;
    if (!el) return;
    const target = panel === "chat" ? 0 : el.scrollWidth / 2;
    el.scrollTo({ left: target, behavior: "smooth" });
  }, []);

  return { isCompact, scrollRef, activePanel, scrollToPanel } as const;
}
