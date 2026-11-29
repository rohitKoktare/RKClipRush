import { describe, expect, it } from "vitest";
import { isPublicPath, safeRedirectPath } from "./routes";

describe("isPublicPath", () => {
  it.each(["/login", "/auth/callback", "/api/health"])("treats %s as public", (p) => {
    expect(isPublicPath(p)).toBe(true);
  });

  it.each(["/", "/projects", "/loginx", "/api/healthcheck", "/settings"])("protects %s", (p) => {
    expect(isPublicPath(p)).toBe(false);
  });
});

describe("safeRedirectPath", () => {
  it("keeps same-origin paths", () => {
    expect(safeRedirectPath("/projects/abc")).toBe("/projects/abc");
  });

  it.each([null, undefined, "", "https://evil.example", "//evil.example", "/\\evil.example", "projects"])(
    "falls back for %s",
    (value) => {
      expect(safeRedirectPath(value)).toBe("/");
    },
  );
});
