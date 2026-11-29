import { NextResponse, type NextRequest } from "next/server";
import { getYouTubeRedirectUri } from "@/lib/env";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import { connectYouTube, WorkerError } from "@/lib/worker-client";
import { OAUTH_COOKIE, parseFlowState, statesMatch } from "@/lib/youtube-oauth";

/**
 * Google redirects here after consent. We check the CSRF state, then hand the
 * one-time code and PKCE verifier to the worker, which exchanges it and stores
 * the refresh token encrypted. Tokens never reach this app or the browser.
 */
export async function GET(request: NextRequest) {
  const { searchParams, origin } = request.nextUrl;
  const settings = new URL("/settings", origin);
  const finish = (outcome: string, message?: string) => {
    settings.searchParams.set("youtube", outcome);
    if (message) settings.searchParams.set("message", message.slice(0, 300));
    const res = NextResponse.redirect(settings);
    res.cookies.set(OAUTH_COOKIE, "", { path: "/api/youtube", maxAge: 0 });
    return res;
  };

  const flow = parseFlowState(request.cookies.get(OAUTH_COOKIE)?.value);
  if (!flow || !statesMatch(flow.state, searchParams.get("state"))) {
    return finish("error", "The connection request expired or did not come from this browser. Please try again.");
  }
  if (searchParams.get("error")) return finish("denied");
  const code = searchParams.get("code");
  if (!code) return finish("error", "Google did not return an authorisation code.");

  const supabase = await createSupabaseServerClient();
  const { data: userData } = supabase ? await supabase.auth.getUser() : { data: { user: null } };
  const user = userData.user;
  if (!supabase || !user) return NextResponse.redirect(new URL("/login?next=/settings", origin));

  // RLS: the profile is the caller's own, and the org select only succeeds for members.
  const { data: profile } = await supabase
    .from("profiles")
    .select("default_organization_id")
    .eq("id", user.id)
    .maybeSingle();
  const organizationId = (profile as { default_organization_id: string | null } | null)?.default_organization_id;
  const { data: org } = organizationId
    ? await supabase.from("organizations").select("id").eq("id", organizationId).maybeSingle()
    : { data: null };
  if (!organizationId || !org) return finish("error", "Your account has no workspace yet.");

  try {
    const result = await connectYouTube({
      code,
      codeVerifier: flow.verifier,
      redirectUri: getYouTubeRedirectUri(),
      organizationId,
      userId: user.id,
    });
    return finish("connected", `Connected ${result.channelTitle}.`);
  } catch (e) {
    // 400s carry a user-facing explanation from the worker; anything else stays generic.
    const message =
      e instanceof WorkerError && e.status === 400 ? e.message : "Could not connect the channel. Please try again.";
    if (!(e instanceof WorkerError && e.status === 400)) console.error("youtube connect failed", e);
    return finish("error", message);
  }
}
