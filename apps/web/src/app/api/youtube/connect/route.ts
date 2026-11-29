import { NextResponse, type NextRequest } from "next/server";
import { getGoogleOAuthClientId, getYouTubeRedirectUri } from "@/lib/env";
import { youtubeConnectConfigured } from "@/lib/health";
import { getCurrentUser } from "@/lib/supabase/server";
import {
  buildGoogleAuthUrl,
  createFlowState,
  OAUTH_COOKIE,
  OAUTH_COOKIE_MAX_AGE,
  serializeFlowState,
} from "@/lib/youtube-oauth";

/**
 * Starts the "Connect YouTube channel" flow: sets a short-lived httpOnly
 * cookie holding the CSRF state and PKCE verifier, then redirects to Google.
 */
export async function GET(request: NextRequest) {
  const settings = new URL("/settings", request.nextUrl.origin);
  const clientId = getGoogleOAuthClientId();
  if (!youtubeConnectConfigured() || !clientId) {
    settings.searchParams.set("youtube", "not_configured");
    return NextResponse.redirect(settings);
  }

  const user = await getCurrentUser();
  if (!user) return NextResponse.redirect(new URL("/login?next=/settings", request.nextUrl.origin));

  const flow = createFlowState();
  const response = NextResponse.redirect(
    buildGoogleAuthUrl({
      clientId,
      redirectUri: getYouTubeRedirectUri(),
      state: flow.state,
      verifier: flow.verifier,
      loginHint: user.email ?? undefined,
    }),
  );
  response.cookies.set(OAUTH_COOKIE, serializeFlowState(flow), {
    httpOnly: true,
    secure: request.nextUrl.protocol === "https:",
    // Lax: the cookie must come back on Google's top-level redirect to our callback.
    sameSite: "lax",
    path: "/api/youtube",
    maxAge: OAUTH_COOKIE_MAX_AGE,
  });
  return response;
}
