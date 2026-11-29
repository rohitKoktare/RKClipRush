import "server-only";

import type { SupabaseClient } from "@supabase/supabase-js";
import type { UserStartableJobType } from "@cliprush/api-contracts";
import { getWorkerConfig } from "@/lib/env";
import { enqueueJob, WorkerError } from "@/lib/worker-client";

export type StartJobResult =
  | { ok: true; jobId: string; existing: boolean; dispatched: boolean }
  | { ok: false; error: string };

interface ProjectForJob {
  id: string;
  organization_id: string;
}

/**
 * Creates a processing_jobs row as the signed-in user (RLS) and asks the
 * worker to run it.
 *
 * Postgres is the outbox: if the dispatch call fails, the row stays `queued`
 * and the worker's reconciler picks it up, so the user's request is never lost.
 * A job of the same type that is already queued/running is reused instead of
 * starting a duplicate.
 */
export async function startJob(
  supabase: SupabaseClient,
  userId: string,
  project: ProjectForJob,
  type: UserStartableJobType,
  requestId: string,
  /** The clip or source video the job works on; its id is added to the payload. */
  target?: { key: "clipId" | "sourceVideoId" | "exportId"; id: string },
  /** Extra payload fields for the worker (for example autoCaptions). */
  extraPayload: Record<string, unknown> = {},
): Promise<StartJobResult> {
  let activeQuery = supabase
    .from("processing_jobs")
    .select("id")
    .eq("project_id", project.id)
    .eq("type", type)
    .in("status", ["queued", "running"]);
  if (target) activeQuery = activeQuery.eq(`payload->>${target.key}`, target.id);
  const { data: active } = await activeQuery.limit(1).maybeSingle();
  if (active) return { ok: true, jobId: (active as { id: string }).id, existing: true, dispatched: true };

  const payload = { projectId: project.id, ...(target ? { [target.key]: target.id } : {}), ...extraPayload };
  const idempotencyKey = `${type}:${target?.id ?? project.id}:${requestId}`;
  const { data: inserted, error } = await supabase
    .from("processing_jobs")
    .insert({
      organization_id: project.organization_id,
      project_id: project.id,
      created_by: userId,
      type,
      idempotency_key: idempotencyKey,
      payload,
    })
    .select("id")
    .single();

  let jobId: string;
  if (error?.code === "23505") {
    // Same request submitted twice: return the job the first submission created.
    const { data: existing } = await supabase
      .from("processing_jobs")
      .select("id")
      .eq("organization_id", project.organization_id)
      .eq("idempotency_key", idempotencyKey)
      .single();
    if (!existing) return { ok: false, error: "Could not start the job. Please try again." };
    return { ok: true, jobId: (existing as { id: string }).id, existing: true, dispatched: true };
  } else if (error || !inserted) {
    console.error("startJob insert failed", error);
    return { ok: false, error: "Could not start the job. Please try again." };
  } else {
    jobId = (inserted as { id: string }).id;
  }

  if (!getWorkerConfig()) return { ok: true, jobId, existing: false, dispatched: false };
  try {
    await enqueueJob({
      jobId,
      type,
      // Namespaced by organization: DB uniqueness is per organization, Redis keys are global.
      idempotencyKey: `${project.organization_id}:${idempotencyKey}`,
      payload,
    });
    return { ok: true, jobId, existing: false, dispatched: true };
  } catch (e) {
    console.warn("job dispatch failed; the worker reconciler will pick it up", e instanceof WorkerError ? e.message : e);
    return { ok: true, jobId, existing: false, dispatched: false };
  }
}
