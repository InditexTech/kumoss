// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, afterEach, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import DocumentationButton from "./DocumentationButton";

afterEach(() => {
  vi.unstubAllEnvs();
});

const docsLink = () => screen.queryByRole("link", { name: "Documentation" });

describe("DocumentationButton", () => {
  it("links to the official documentation in a new tab by default", () => {
    render(<DocumentationButton />);

    const link = docsLink();
    expect(link).toHaveAttribute("href", "https://inditextech.github.io/kumoss/");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    // The Material Symbols "docs" glyph, not a stock MUI icon.
    expect(link?.querySelector("svg path")?.getAttribute("d")).toMatch(/^M7,22q/);
    expect(link?.querySelector("img")).toBeNull();
  });

  it("uses the build-time URL and icon", () => {
    vi.stubEnv("VITE_DOCUMENTATION_URL", "https://docs.example.com/runbook");
    vi.stubEnv("VITE_DOCUMENTATION_ICON_URL", "/static/docs.svg");
    render(<DocumentationButton />);

    const link = docsLink();
    expect(link).toHaveAttribute("href", "https://docs.example.com/runbook");
    expect(link?.querySelector("img")).toHaveAttribute("src", "/static/docs.svg");
  });

  it("is hidden when the URL is blank", () => {
    vi.stubEnv("VITE_DOCUMENTATION_URL", "");
    render(<DocumentationButton />);

    expect(docsLink()).toBeNull();
  });

  it("never renders a non-http URL", () => {
    vi.stubEnv("VITE_DOCUMENTATION_URL", "javascript:alert(1)");
    render(<DocumentationButton />);

    expect(docsLink()).toBeNull();
  });

  it.each(["javascript:alert(1)", "//evil.example.com/x.svg", "static/docs.svg"])(
    "falls back to the built-in icon for the unsafe icon %s",
    (icon) => {
      vi.stubEnv("VITE_DOCUMENTATION_ICON_URL", icon);
      render(<DocumentationButton />);

      expect(docsLink()?.querySelector("img")).toBeNull();
    },
  );
});
