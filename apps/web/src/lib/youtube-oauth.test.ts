import { createHash } from "node:crypto";
import { describe, expect, it } from "vitest";
import {
  buildGoogleAuthUrl,
  codeChallenge,
  createFlowState,
  parseFlowState,
  serializeFlowState,
  statesMatch,
} from "./youtube-oauth";

describe("PKCE", () => {
  it("creates RFC 7636-compliant verifiers and unique states", () => {
    const a = createFlowState();
    const b = createFlowState();
    expect(a.verifier).toMatch(/^[A-Za-z0-9_-]{43,128}$/);
    expect(a.state).toHaveLength(43);
    expect(a.state).not.toBe(b.state);
  });

  it("derives the S256 challenge", () => {
    // Test vector from RFC 7636 appendix B.
    expect(codeChallenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")).toBe(
      "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
    );
    const verifier = "x".repeat(43);
    const expected = createHash("sha256").update(verifier).digest("base64url");
    expect(codeChallenge(verifier)).toBe(expected);
  });
});

describe("buildGoogleAuthUrl", () => {
  it("requests read-only scopes, offline access and PKCE", () => {
    const url = new URL(
      buildGoogleAuthUrl({ clientId: "cid", redirectUri: "http://localhost:3000/api/youtube/callback", state: "s", verifier: "v".repeat(43) }),
    );
    expect(url.origin + url.pathname).toBe("https://accounts.google.com/o/oauth2/v2/auth");
    const p = url.searchParams;
    expect(p.get("scope")?.split(" ")).toEqual([
      "openid",
      "https://www.googleapis.com/auth/youtube.readonly",
      "https://www.googleapis.com/auth/yt-analytics.readonly",
    ]);
    expect(p.get("access_type")).toBe("offline");
    expect(p.get("prompt")).toBe("consent");
    expect(p.get("code_challenge_method")).toBe("S256");
    expect(p.get("code_challenge")).toBe(codeChallenge("v".repeat(43)));
    expect(p.get("redirect_uri")).toBe("http://localhost:3000/api/youtube/callback");
    expect(p.get("state")).toBe("s");
  });
});

describe("flow state cookie", () => {
  it("round-trips", () => {
    const flow = createFlowState();
    expect(parseFlowState(serializeFlowState(flow))).toEqual(flow);
  });

  it.each([undefined, "", "a.b", "only-one-part", `${"a".repeat(43)}.${"b".repeat(43)}.extra`])(
    "rejects malformed value %s",
    (raw) => {
      expect(parseFlowState(raw)).toBeNull();
    },
  );

  it("compares states exactly", () => {
    expect(statesMatch("abc", "abc")).toBe(true);
    expect(statesMatch("abc", "abd")).toBe(false);
    expect(statesMatch("abc", "abcd")).toBe(false);
    expect(statesMatch("abc", null)).toBe(false);
  });
});
