import "server-only";

import {
  connectYouTubeResponseSchema,
  type ConnectYouTubeRequest,
  type ConnectYouTubeResponse,
  type EnqueueJobRequest,
} from "@cliprush/api-contracts";
import { getWorkerConfig } from "@/lib/env";

/**
 * Server-side client for the worker API. The bearer secret never leaves the
 * server. Every call has a timeout so a slow worker cannot hang a page.
 */

export class WorkerError extends Error {
  constructor(
    message: string,
    readonly status: number | null,
  ) {
    super(message);
    this.name = "WorkerError";
  }
}

async function call(path: string, body: unknown, timeoutMs = 10_000): Promise<Response> {
  const config = getWorkerConfig();
  if (!config) throw new WorkerError("The worker is not configured (WORKER_API_URL / WORKER_API_SECRET).", null);
  let res: Response;
  try {
    res = await fetch(`${config.url}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${config.secret}` },
      body: JSON.stringify(body),
      cache: "no-store",
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch {
    throw new WorkerError("The worker is unreachable.", null);
  }
  if (!res.ok) {
    const detail = await res
      .json()
      .then((b: unknown) => (b && typeof b === "object" && "detail" in b ? String(b.detail) : null))
      .catch(() => null);
    throw new WorkerError(detail ?? `Worker error ${res.status}`, res.status);
  }
  return res;
}

export interface WorkerCapabilities {
  scriptWriter: { available: boolean; provider: string | null; model: string | null; paid: boolean };
}

const OFF: WorkerCapabilities = { scriptWriter: { available: false, provider: null, model: null, paid: false } };

/** Optional worker features. Never throws: an unreachable worker reports everything as off. */
export async function getCapabilities(): Promise<WorkerCapabilities> {
  const config = getWorkerConfig();
  if (!config) return OFF;
  try {
    const res = await fetch(`${config.url}/capabilities`, {
      headers: { Authorization: `Bearer ${config.secret}` },
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    if (!res.ok) return OFF;
    const body = (await res.json()) as Partial<WorkerCapabilities>;
    const s = body.scriptWriter;
    return s && typeof s.available === "boolean"
      ? { scriptWriter: { available: s.available, provider: s.provider ?? null, model: s.model ?? null, paid: Boolean(s.paid) } }
      : OFF;
  } catch {
    return OFF;
  }
}

export async function enqueueJob(request: EnqueueJobRequest): Promise<void> {
  await call("/jobs", request);
}

export async function connectYouTube(request: ConnectYouTubeRequest): Promise<ConnectYouTubeResponse> {
  // Code exchange + several Google calls: allow more time.
  const res = await call("/youtube/connections", request, 30_000);
  return connectYouTubeResponseSchema.parse(await res.json());
}

export async function disconnectYouTube(connectionId: string, organizationId: string): Promise<void> {
  await call(`/youtube/connections/${encodeURIComponent(connectionId)}/disconnect`, { organizationId }, 20_000);
}
