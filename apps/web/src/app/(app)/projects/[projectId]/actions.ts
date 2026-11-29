"use server";

import { startProjectJobRequestSchema, type StartProjectJobRequest } from "@cliprush/api-contracts";
import { startJob, type StartJobResult } from "@/lib/jobs/start-job";
import { createSupabaseServerClient } from "@/lib/supabase/server";

/** Starts a user-triggerable job (metadata or retention fetch) for a project. */
export async function startProjectJob(input: StartProjectJobRequest): Promise<StartJobResult> {
  const parsed = startProjectJobRequestSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: "Invalid request." };
  const { projectId, type, requestId } = parsed.data;

  const supabase = await createSupabaseServerClient();
  if (!supabase) return { ok: false, error: "Jobs can't run in demo mode. Configure Supabase first." };
  const { data: userData } = await supabase.auth.getUser();
  if (!userData.user) return { ok: false, error: "Your session has expired. Please sign in again." };

  // RLS: only returns the project if the user belongs to its organization.
  const { data: project } = await supabase
    .from("projects")
    .select("id, organization_id, youtube_video_id, youtube_metadata, youtube_connection_id")
    .eq("id", projectId)
    .maybeSingle();
  if (!project) return { ok: false, error: "Project not found." };
  const p = project as {
    id: string;
    organization_id: string;
    youtube_video_id: string | null;
    youtube_metadata: unknown;
    youtube_connection_id: string | null;
  };

  if (!p.youtube_video_id) return { ok: false, error: "This project has no YouTube link." };
  if (type === "retention_fetch") {
    if (!p.youtube_metadata) return { ok: false, error: "Fetch the video's metadata first." };
    if (!p.youtube_connection_id) {
      return { ok: false, error: "Retention is only available for videos on your connected channel." };
    }
  }

  return startJob(supabase, userData.user.id, p, type, requestId);
}
