// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { renderHook } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { useBreakpoint } from "./useBreakpoint";

function mockMatchMedia(width: number) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: evaluateQuery(query, width),
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }));
}

function evaluateQuery(query: string, width: number): boolean {
  const maxMatch = query.match(/max-width:\s*([\d.]+)px/);
  const minMatch = query.match(/min-width:\s*([\d.]+)px/);

  if (maxMatch && minMatch) {
    return width <= parseFloat(maxMatch[1]) && width >= parseFloat(minMatch[1]);
  }
  if (maxMatch) return width <= parseFloat(maxMatch[1]);
  if (minMatch) return width >= parseFloat(minMatch[1]);
  return false;
}

describe("useBreakpoint", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("returns isMobile=true for viewport < 600px", () => {
    mockMatchMedia(375);
    const { result } = renderHook(() => useBreakpoint());
    expect(result.current.isMobile).toBe(true);
    expect(result.current.isTablet).toBe(false);
    expect(result.current.isDesktop).toBe(false);
    expect(result.current.isCompactDesktop).toBe(false);
  });

  it("returns isTablet=true for viewport between 600-899px", () => {
    mockMatchMedia(768);
    const { result } = renderHook(() => useBreakpoint());
    expect(result.current.isMobile).toBe(false);
    expect(result.current.isTablet).toBe(true);
    expect(result.current.isDesktop).toBe(false);
    expect(result.current.isCompactDesktop).toBe(false);
  });

  it("returns isCompactDesktop=true for viewport between 900-1399px", () => {
    mockMatchMedia(1200);
    const { result } = renderHook(() => useBreakpoint());
    expect(result.current.isMobile).toBe(false);
    expect(result.current.isTablet).toBe(false);
    expect(result.current.isDesktop).toBe(true);
    expect(result.current.isCompactDesktop).toBe(true);
  });

  it("returns isDesktop=true for viewport >= 1400px", () => {
    mockMatchMedia(1440);
    const { result } = renderHook(() => useBreakpoint());
    expect(result.current.isMobile).toBe(false);
    expect(result.current.isTablet).toBe(false);
    expect(result.current.isDesktop).toBe(true);
    expect(result.current.isCompactDesktop).toBe(false);
  });
});
