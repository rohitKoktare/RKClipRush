import { createHash, randomBytes, timingSafeEqual } from "node:crypto";

/**
 * Google OAuth helpers for connecting a YouTube channel (authorization code
 * flow with PKCE and a CSRF state, both kept in a short-lived httpOnly cookie).
 * Pure functions, unit-tested; route handlers do the I/O.
 */

export const GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth";

/** Read-only scopes. `openid` gives a stable Google account id (sub). */
export const YOUTUBE_SCOPES = [
  "openid",
  "https://www.googleapis.com/auth/youtube.readonly",
  "https://www.googleapis.com/auth/yt-analytics.readonly",
] as const;

export const OAUTH_COOKIE = "cr_yt_oauth";
export const OAUTH_COOKIE_MAX_AGE = 600; // seconds

export interface OAuthFlowState {
  state: string;
  verifier: string;
}

export function base64url(bytes: Buffer): string {
  return bytes.toString("base64").replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function createFlowState(): OAuthFlowState {
  // 64 random bytes -> 86-char verifier (RFC 7636 allows 43-128).
  return { state: base64url(randomBytes(32)), verifier: base64url(randomBytes(64)) };
}

export function codeChallenge(verifier: string): string {
  return base64url(createHash("sha256").update(verifier).digest());
}

export function buildGoogleAuthUrl(options: {
  clientId: string;
  redirectUri: string;
  state: string;
  verifier: string;
  loginHint?: string;
}): string {
  const url = new URL(GOOGLE_AUTH_URL);
  url.search = new URLSearchParams({
    client_id: options.clientId,
    redirect_uri: options.redirectUri,
    response_type: "code",
    scope: YOUTUBE_SCOPES.join(" "),
    // Offline access + forced consent so Google issues a refresh token every time.
    access_type: "offline",
    prompt: "consent",
    include_granted_scopes: "true",
    state: options.state,
    code_challenge: codeChallenge(options.verifier),
    code_challenge_method: "S256",
    ...(options.loginHint ? { login_hint: options.loginHint } : {}),
  }).toString();
  return url.toString();
}

export function serializeFlowState(flow: OAuthFlowState): string {
  return `${flow.state}.${flow.verifier}`;
}

export function parseFlowState(raw: string | undefined): OAuthFlowState | null {
  if (!raw) return null;
  const [state, verifier, ...rest] = raw.split(".");
  if (!state || !verifier || rest.length > 0) return null;
  if (!/^[A-Za-z0-9_-]{43}$/.test(state) || !/^[A-Za-z0-9_-]{43,128}$/.test(verifier)) return null;
  return { state, verifier };
}

/** Constant-time comparison of the state returned by Google with the cookie copy. */
export function statesMatch(expected: string, received: string | null): boolean {
  if (!received) return false;
  const a = Buffer.from(expected);
  const b = Buffer.from(received);
  return a.length === b.length && timingSafeEqual(a, b);
}
