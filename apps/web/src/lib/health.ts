import "server-only";

import type { ComponentHealth, WebHealthResponse } from "@cliprush/api-contracts";
import { getGoogleOAuthClientId, getSupabaseConfig, getWorkerConfig } from "@/lib/env";

const TIMEOUT_MS = 2500;

async function probe(url: string, init?: RequestInit): Promise<{ health: ComponentHealth; body: unknown }> {
  try {
    const res = await fetch(url, { ...init, cache: "no-store", signal: AbortSignal.timeout(TIMEOUT_MS) });
    const body: unknown = await res.json().catch(() => null);
    return { health: res.ok ? { status: "ok" } : { status: "down", detail: `HTTP ${res.status}` }, body };
  } catch (error) {
    const detail = error instanceof Error && error.name === "TimeoutError" ? "timed out" : "unreachable";
    return { health: { status: "down", detail }, body: null };
  }
}

/** Reads a `{status}` component from the worker's /ready body. */
function workerComponent(body: unknown, key: string, envHint: string): ComponentHealth {
  const component =
    body && typeof body === "object" && key in body ? (body as Record<string, { status?: string }>)[key] : null;
  if (component?.status === "ok") return { status: "ok", detail: "configured on the worker" };
  return { status: "unconfigured", detail: `${envHint} not set on the worker` };
}

/**
 * Checks each integration without exposing secrets. Callers must be dynamic
 * (request-time) because this performs live network checks.
 *
 * YouTube/Google credentials live on the worker, so their status comes from
 * the worker's /ready endpoint (configuration only; no quota is spent).
 */
export async function checkHealth(): Promise<WebHealthResponse> {
  const supabaseConfig = getSupabaseConfig();
  const workerConfig = getWorkerConfig();

  const supabasePromise = supabaseConfig
    ? probe(`${supabaseConfig.url}/auth/v1/health`, { headers: { apikey: supabaseConfig.publishableKey } }).then(
        (r) => r.health,
      )
    : Promise.resolve<ComponentHealth>({ status: "unconfigured", detail: "NEXT_PUBLIC_SUPABASE_* not set" });

  // /ready returns 503 when Redis is down but still reports configuration.
  const workerPromise = workerConfig ? probe(`${workerConfig.url}/ready`) : null;

  const [supabase, workerProbe] = await Promise.all([supabasePromise, workerPromise]);

  let worker: ComponentHealth;
  if (!workerProbe) {
    worker = { status: "unconfigured", detail: "WORKER_API_URL / WORKER_API_SECRET not set" };
  } else if (workerProbe.health.status === "ok") {
    worker = { status: "ok" };
  } else if (workerProbe.body) {
    worker = { status: "down", detail: "worker is up but Redis is unavailable" };
  } else {
    worker = workerProbe.health;
  }

  const youtubeDataApi = workerProbe?.body
    ? workerComponent(workerProbe.body, "youtubeDataApi", "YOUTUBE_API_KEY")
    : ({ status: "unconfigured", detail: "needs a reachable worker" } satisfies ComponentHealth);

  let googleOAuth: ComponentHealth;
  if (!getGoogleOAuthClientId()) {
    googleOAuth = { status: "unconfigured", detail: "GOOGLE_OAUTH_CLIENT_ID not set in the web app" };
  } else if (workerProbe?.body) {
    googleOAuth = workerComponent(workerProbe.body, "googleOauth", "GOOGLE_OAUTH_* / TOKEN_ENCRYPTION_KEY");
  } else {
    googleOAuth = { status: "unconfigured", detail: "needs a reachable worker" };
  }

  const components = { supabase, worker, youtubeDataApi, googleOAuth };
  const degraded = Object.values(components).some((c) => c.status === "down");
  return { status: degraded ? "degraded" : "ok", version: "0.2.0", components };
}

/** True when everything needed to connect a YouTube channel is configured. */
export function youtubeConnectConfigured(): boolean {
  return Boolean(getSupabaseConfig() && getWorkerConfig() && getGoogleOAuthClientId());
}
