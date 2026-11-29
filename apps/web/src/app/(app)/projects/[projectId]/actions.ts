"use server";

import {
  createClipRequestSchema,
  registerAudioTrackRequestSchema,
  registerSourceRequestSchema,
  startProjectJobRequestSchema,
  type CreateClipRequest,
  type RegisterAudioTrackRequest,
  type RegisterSourceRequest,
  type StartProjectJobRequest,
} from "@cliprush/api-contracts";
import { z } from "zod";
import { CLIP_DURATIONS } from "@cliprush/shared-types";
import { formatTimestamp } from "@/lib/format";
import { startJob, type StartJobResult } from "@/lib/jobs/start-job";
import { createSupabaseServerClient } from "@/lib/supabase/server";

type Supabase = NonNullable<Awaited<ReturnType<typeof createSupabaseServerClient>>>;

async function authorise(): Promise<{ ok: true; supabase: Supabase; userId: string } | { ok: false; error: string }> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return { ok: false, error: "This needs Supabase. Configure it first (see docs/DEVELOPMENT.md)." };
  const { data } = await supabase.auth.getUser();
  if (!data.user) return { ok: false, error: "Your session has expired. Please sign in again." };
  return { ok: true, supabase, userId: data.user.id };
}

interface ProjectRow {
  id: string;
  organization_id: string;
  youtube_video_id: string | null;
  youtube_metadata: unknown;
  youtube_connection_id: string | null;
}

async function loadProject(supabase: Supabase, projectId: string): Promise<ProjectRow | null> {
  // RLS: only returns the project if the user belongs to its organization.
  const { data } = await supabase
    .from("projects")
    .select("id, organization_id, youtube_video_id, youtube_metadata, youtube_connection_id")
    .eq("id", projectId)
    .maybeSingle();
  return (data as ProjectRow | null) ?? null;
}

/** Starts a user-triggerable job for a project (and, for media jobs, a specific clip or source). */
export async function startProjectJob(input: StartProjectJobRequest): Promise<StartJobResult> {
  const parsed = startProjectJobRequestSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: "Invalid request." };
  const { projectId, type, requestId, targetId, autoCaptions, script } = parsed.data;

  const auth = await authorise();
  if (!auth.ok) return auth;
  const { supabase, userId } = auth;
  const p = await loadProject(supabase, projectId);
  if (!p) return { ok: false, error: "Project not found." };

  if (type === "metadata_fetch" || type === "retention_fetch" || type === "public_discovery") {
    if (!p.youtube_video_id) return { ok: false, error: "This project has no YouTube link." };
    if (type === "retention_fetch") {
      if (!p.youtube_metadata) return { ok: false, error: "Fetch the video's metadata first." };
      if (!p.youtube_connection_id) {
        return { ok: false, error: "Retention is only available for videos on your connected channel." };
      }
    }
    return startJob(supabase, userId, p, type, requestId);
  }

  if (!targetId) return { ok: false, error: "Choose what to process." };

  if (type === "media_extract" || type === "highlight_detect") {
    const { data: source } = await supabase
      .from("source_videos")
      .select("id, status")
      .eq("id", targetId)
      .eq("project_id", projectId)
      .maybeSingle();
    if (!source) return { ok: false, error: "Source video not found." };
    if (type === "highlight_detect" && (source as { status?: string }).status !== "ready") {
      return { ok: false, error: "The video isn't ready yet. Wait for processing to finish." };
    }
    return startJob(supabase, userId, p, type, requestId, { key: "sourceVideoId", id: targetId });
  }

  // caption_generate / clip_render work on a clip whose source video must be ready.
  const { data: clip } = await supabase
    .from("clips")
    .select("id, source_video_id")
    .eq("id", targetId)
    .eq("project_id", projectId)
    .maybeSingle();
  if (!clip) return { ok: false, error: "Short not found." };
  if (type === "script_generate") {
    // Text only (titles, hint, transcript): it does not need the video.
    return startJob(supabase, userId, p, type, requestId, { key: "clipId", id: targetId }, {
      tone: script?.tone ?? "hype",
      ...(script?.hint ? { hint: script.hint } : {}),
    });
  }
  const sourceId = (clip as { source_video_id: string | null }).source_video_id;
  const { data: source } = sourceId
    ? await supabase.from("source_videos").select("status").eq("id", sourceId).maybeSingle()
    : { data: null };
  if ((source as { status: string } | null)?.status !== "ready") {
    return { ok: false, error: "The source video isn't ready yet. Wait for processing to finish." };
  }
  return startJob(
    supabase,
    userId,
    p,
    type,
    requestId,
    { key: "clipId", id: targetId },
    type === "clip_render" && autoCaptions ? { autoCaptions: true } : {},
  );
}

export type RegisterSourceResult = { ok: true; sourceVideoId: string } | { ok: false; error: string };

/**
 * Registers a file the browser already uploaded to the source-videos bucket and starts probing it.
 * The user must attest that they have the rights to the video; it is never taken from YouTube.
 */
export async function registerSourceVideo(input: RegisterSourceRequest): Promise<RegisterSourceResult> {
  const parsed = registerSourceRequestSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: parsed.error.issues[0]?.message ?? "Invalid request." };
  const v = parsed.data;

  const auth = await authorise();
  if (!auth.ok) return auth;
  const { supabase, userId } = auth;
  const project = await loadProject(supabase, v.projectId);
  if (!project) return { ok: false, error: "Project not found." };
  if (!v.storagePath.startsWith(`${project.organization_id}/${project.id}/`)) {
    return { ok: false, error: "The upload is not in this project's folder." };
  }

  const { data, error } = await supabase
    .from("source_videos")
    .insert({
      organization_id: project.organization_id,
      project_id: project.id,
      uploaded_by: userId,
      storage_bucket: "source-videos",
      storage_path: v.storagePath,
      original_filename: v.originalFilename,
      mime_type: v.mimeType,
      size_bytes: v.sizeBytes,
      rights_basis: v.rightsBasis,
      rights_attested_by: userId,
    })
    .select("id")
    .single();
  if (error || !data) {
    console.error("registerSourceVideo failed", error);
    return { ok: false, error: "Could not save the upload. Please try again." };
  }
  const sourceVideoId = (data as { id: string }).id;
  const started = await startJob(supabase, userId, project, "media_extract", crypto.randomUUID(), {
    key: "sourceVideoId",
    id: sourceVideoId,
  });
  if (!started.ok) console.warn("media_extract could not be started", started.error);
  return { ok: true, sourceVideoId };
}

export type CreateClipResult = { ok: true; clipId: string } | { ok: false; error: string };

/** Creates a short (clip) from a time range of a ready source video. Defaults to 30 seconds. */
export async function createClip(input: CreateClipRequest): Promise<CreateClipResult> {
  const parsed = createClipRequestSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: "Invalid request." };
  const v = parsed.data;

  const auth = await authorise();
  if (!auth.ok) return auth;
  const { supabase, userId } = auth;
  const project = await loadProject(supabase, v.projectId);
  if (!project) return { ok: false, error: "Project not found." };

  const { data: source } = await supabase
    .from("source_videos")
    .select("id, status, duration_seconds")
    .eq("id", v.sourceVideoId)
    .eq("project_id", v.projectId)
    .maybeSingle();
  const s = source as { status: string; duration_seconds: number | string | null } | null;
  if (!s) return { ok: false, error: "Source video not found." };
  if (s.status !== "ready") return { ok: false, error: "The source video is still being processed." };

  const limit = Number(s.duration_seconds ?? 0);
  const start = Math.min(v.startSeconds, Math.max(0, limit - 3));
  const end = Math.min(v.endSeconds ?? start + 30, start + 60, limit || start + 30);
  if (end - start < 3) return { ok: false, error: "That moment is too close to the end of the video." };
  const span = end - start;
  const targetDuration = CLIP_DURATIONS.find((d) => d >= span) ?? 60;

  const { data: template } = await supabase
    .from("caption_templates")
    .select("id")
    .eq("key", "bold-pop")
    .is("organization_id", null)
    .maybeSingle();

  const { data, error } = await supabase
    .from("clips")
    .insert({
      organization_id: project.organization_id,
      project_id: project.id,
      candidate_id: v.candidateId ?? null,
      source_video_id: v.sourceVideoId,
      created_by: userId,
      title: v.title ?? `Short at ${formatTimestamp(start)}`,
      start_seconds: start,
      end_seconds: end,
      target_duration: targetDuration,
      caption_template_id: (template as { id: string } | null)?.id ?? null,
      caption_style: {},
      crop: { mode: "fill", centerX: 0.5 },
    })
    .select("id")
    .single();
  if (error || !data) {
    console.error("createClip failed", error);
    return { ok: false, error: "Could not create the short. Please try again." };
  }
  return { ok: true, clipId: (data as { id: string }).id };
}

export type RegisterAudioTrackResult = { ok: true; trackId: string } | { ok: false; error: string };

/**
 * Adds a music file the browser already uploaded to the audio-tracks bucket to the workspace's
 * library. The user attests that they may use it (most commercial songs need a licence).
 */
export async function registerAudioTrack(input: RegisterAudioTrackRequest): Promise<RegisterAudioTrackResult> {
  const parsed = registerAudioTrackRequestSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: parsed.error.issues[0]?.message ?? "Invalid request." };
  const v = parsed.data;

  const auth = await authorise();
  if (!auth.ok) return auth;
  const { supabase, userId } = auth;
  const project = await loadProject(supabase, v.projectId);
  if (!project) return { ok: false, error: "Project not found." };
  if (!v.storagePath.startsWith(`${project.organization_id}/audio/`)) {
    return { ok: false, error: "The upload is not in this workspace's music folder." };
  }

  const { data, error } = await supabase
    .from("audio_tracks")
    .insert({
      organization_id: project.organization_id,
      uploaded_by: userId,
      title: v.title,
      storage_path: v.storagePath,
      mime_type: v.mimeType,
      size_bytes: v.sizeBytes,
      duration_seconds: Math.round(v.durationSeconds * 1000) / 1000,
      rights_basis: v.rightsBasis,
      rights_attested_by: userId,
    })
    .select("id")
    .single();
  if (error || !data) {
    console.error("registerAudioTrack failed", error);
    return { ok: false, error: "Could not save the music. Please try again." };
  }
  return { ok: true, trackId: (data as { id: string }).id };
}

/** Removes a music track from the library and storage. Shorts that used it render without music. */
export async function deleteAudioTrack(trackId: string): Promise<{ ok: true } | { ok: false; error: string }> {
  if (!z.uuid().safeParse(trackId).success) return { ok: false, error: "Invalid request." };
  const auth = await authorise();
  if (!auth.ok) return auth;
  const { supabase } = auth;
  // RLS: only returns (and deletes) tracks in the user's organizations.
  const { data } = await supabase.from("audio_tracks").select("storage_path").eq("id", trackId).maybeSingle();
  if (!data) return { ok: false, error: "Music not found." };
  const { error } = await supabase.from("audio_tracks").delete().eq("id", trackId);
  if (error) {
    console.error("deleteAudioTrack failed", error);
    return { ok: false, error: "Could not delete the music." };
  }
  const removed = await supabase.storage.from("audio-tracks").remove([(data as { storage_path: string }).storage_path]);
  if (removed.error) console.warn("audio file left in storage", removed.error.message);
  return { ok: true };
}
