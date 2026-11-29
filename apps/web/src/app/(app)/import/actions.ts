"use server";

import { redirect } from "next/navigation";
import { z } from "zod";
import { createProjectRequestSchema, type CreateProjectInput } from "@cliprush/api-contracts";
import { startJob } from "@/lib/jobs/start-job";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export type CreateProjectResult = {
  ok: false;
  error: string;
  fieldErrors?: Partial<Record<keyof CreateProjectInput, string[]>>;
};

/**
 * Creates a project row for a YouTube link, queues a metadata_fetch job
 * (YouTube Data API, run by the worker) and redirects to the new project.
 * It never downloads the video.
 */
export async function createProject(input: CreateProjectInput): Promise<CreateProjectResult> {
  const parsed = createProjectRequestSchema.safeParse(input);
  if (!parsed.success) {
    return {
      ok: false,
      error: "Please fix the highlighted fields.",
      fieldErrors: z.flattenError(parsed.error).fieldErrors,
    };
  }

  const supabase = await createSupabaseServerClient();
  if (!supabase) {
    return {
      ok: false,
      error: "Projects can't be saved in demo mode. Configure Supabase (see docs/DEVELOPMENT.md) to enable this.",
    };
  }

  const { data: userData } = await supabase.auth.getUser();
  const user = userData.user;
  if (!user) return { ok: false, error: "Your session has expired. Please sign in again." };

  const { data: profile, error: profileError } = await supabase
    .from("profiles")
    .select("default_organization_id")
    .eq("id", user.id)
    .maybeSingle();
  const organizationId = (profile as { default_organization_id: string | null } | null)?.default_organization_id;
  if (profileError || !organizationId) {
    return { ok: false, error: "Your account has no workspace yet. Try signing out and in again." };
  }

  const { data: project, error } = await supabase
    .from("projects")
    .insert({
      organization_id: organizationId,
      created_by: user.id,
      title: parsed.data.title,
      youtube_video_id: parsed.data.youtubeUrl,
      status: "awaiting_source",
    })
    .select("id")
    .single();

  if (error || !project) {
    console.error("createProject failed", error);
    return { ok: false, error: "Could not create the project. Please try again." };
  }

  const projectId = (project as { id: string }).id;
  // Kick off metadata right away. Best effort: if it fails, the project page offers a retry
  // and a queued row is picked up by the worker's reconciler.
  await startJob(
    supabase,
    user.id,
    { id: projectId, organization_id: organizationId },
    "metadata_fetch",
    crypto.randomUUID(),
  ).catch((e: unknown) => console.warn("metadata_fetch could not be started", e));

  redirect(`/projects/${projectId}`);
}
