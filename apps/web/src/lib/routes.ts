/** Paths reachable without signing in. Everything else requires a session. */
const PUBLIC_PREFIXES = ["/login", "/auth/", "/api/health"];

export function isPublicPath(pathname: string): boolean {
  return PUBLIC_PREFIXES.some((prefix) =>
    prefix.endsWith("/") ? pathname.startsWith(prefix) : pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}

/**
 * Validates a post-login redirect target. Only same-origin absolute paths are
 * allowed, which blocks open redirects such as "//evil.example" or "https://...".
 */
export function safeRedirectPath(next: string | null | undefined, fallback = "/"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) {
    return fallback;
  }
  return next;
}
