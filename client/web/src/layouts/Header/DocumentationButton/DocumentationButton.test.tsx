// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { server } from "@/test/server";
import { authConfigHandler, DEFAULT_AUTH_CONFIG } from "@/test/handlers";
import { loadAuthConfig } from "@/services/auth";
import type { AuthConfigResponse } from "@/types/api";
import DocumentationButton from "./DocumentationButton";

/** Re-serves and re-loads the bootstrap config singleton (see test/authConfig.ts). */
async function serve(overrides: Partial<AuthConfigResponse>) {
  server.use(authConfigHandler({ ...DEFAULT_AUTH_CONFIG, ...overrides }));
  await loadAuthConfig();
}

afterEach(async () => {
  server.use(authConfigHandler(DEFAULT_AUTH_CONFIG));
  await loadAuthConfig();
});

const docsLink = () => screen.queryByRole("link", { name: "Documentation" });

describe("DocumentationButton", () => {
  it("links to the official documentation in a new tab by default", async () => {
    await serve({});
    render(<DocumentationButton />);

    const link = docsLink();
    expect(link).toHaveAttribute("href", "https://inditextech.github.io/kumoss/");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    // The Material Symbols "docs" glyph, not a stock MUI icon.
    expect(link?.querySelector("svg path")?.getAttribute("d")).toMatch(/^M7,22q/);
    expect(link?.querySelector("img")).toBeNull();
  });

  it("uses the configured URL and icon", async () => {
    await serve({
      documentation_url: "https://docs.example.com/runbook",
      documentation_icon_url: "/static/docs.svg",
    });
    render(<DocumentationButton />);

    const link = docsLink();
    expect(link).toHaveAttribute("href", "https://docs.example.com/runbook");
    expect(link?.querySelector("img")).toHaveAttribute("src", "/static/docs.svg");
  });

  it("is hidden when the URL is blank", async () => {
    await serve({ documentation_url: "" });
    render(<DocumentationButton />);

    expect(docsLink()).toBeNull();
  });

  it("never renders a non-http URL", async () => {
    await serve({ documentation_url: "javascript:alert(1)" });
    render(<DocumentationButton />);

    expect(docsLink()).toBeNull();
  });

  it("falls back to the built-in icon for an unsafe icon URL", async () => {
    await serve({ documentation_icon_url: "javascript:alert(1)" });
    render(<DocumentationButton />);

    expect(docsLink()?.querySelector("img")).toBeNull();
  });

  it("defaults to the official documentation when the core omits the field", async () => {
    const legacy: Partial<AuthConfigResponse> = { ...DEFAULT_AUTH_CONFIG };
    delete legacy.documentation_url;
    server.use(authConfigHandler(legacy as AuthConfigResponse));
    await loadAuthConfig();
    render(<DocumentationButton />);

    expect(docsLink()).toHaveAttribute("href", "https://inditextech.github.io/kumoss/");
  });
});
