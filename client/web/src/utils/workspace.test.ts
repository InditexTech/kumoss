// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from "vitest";
import { extractProjectName, formatWorkspaceLabel } from "./workspace";

describe("extractProjectName", () => {
  it("takes the last URI segment", () => {
    expect(
      extractProjectName("https://dev.azure.com/org/project/_git/repo"),
    ).toBe("repo");
    expect(extractProjectName("https://host/repo/")).toBe("repo");
  });

  it("falls back to the input when there is no segment", () => {
    expect(extractProjectName("")).toBe("");
    expect(extractProjectName("/")).toBe("/");
  });
});

describe("formatWorkspaceLabel", () => {
  const uri = "https://dev.azure.com/org/project/_git/repo";

  it("appends the root module path to the project", () => {
    expect(formatWorkspaceLabel({ uri, root_path: "environments/dev" })).toBe(
      "repo / environments/dev",
    );
  });

  it("trims leading ./ and surrounding slashes from the path", () => {
    expect(formatWorkspaceLabel({ uri, root_path: "./environments/dev/" })).toBe(
      "repo / environments/dev",
    );
    expect(formatWorkspaceLabel({ uri, root_path: "/environments/dev" })).toBe(
      "repo / environments/dev",
    );
  });

  it("shows the project alone for a missing or repository-root path", () => {
    for (const root_path of [null, "", " ", ".", "./", "/"]) {
      expect(formatWorkspaceLabel({ uri, root_path })).toBe("repo");
    }
  });
});
