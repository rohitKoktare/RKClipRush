"use server";

import {
  saveCaptionsRequestSchema,
  updateClipRequestSchema,
  type SaveCaptionsRequest,
  type UpdateClipRequest,
} from "@cliprush/api-contracts";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export type SaveResult = { ok: true } | { ok: false; error: string };

async function authorise() {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return { ok: false as const, error: "Saving needs Supabase. Configure it first." };
  const { data } = await supabase.auth.getUser();
  if (!data.user) return { ok: false as const, error: "Your session has expired. Please sign in again." };
  return { ok: true as const, supabase };
}

/** Saves the editor's trim, framing, title and caption style. */
export async function updateClip(input: UpdateClipRequest): Promise<SaveResult> {
  const parsed = updateClipRequestSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: parsed.error.issues[0]?.message ?? "Invalid request." };
  const v = parsed.data;
  const auth = await authorise();
  if (!auth.ok) return auth;

  // RLS: only visible to members of the clip's organization.
  const { data: clip } = await auth.supabase
    .from("clips")
    .select("id, organization_id, source_video_id, status")
    .eq("id", v.clipId)
    .maybeSingle();
  if (!clip) return { ok: false, error: "Short not found." };
  const sourceId = (clip as { source_video_id: string | null }).source_video_id;
  if (sourceId) {
    const { data: source } = await auth.supabase
      .from("source_videos")
      .select("duration_seconds")
      .eq("id", sourceId)
      .maybeSingle();
    const limit = Number((source as { duration_seconds: number | string | null } | null)?.duration_seconds ?? 0);
    if (limit > 0 && v.endSeconds > limit + 0.5) return { ok: false, error: "The end is past the end of the video." };
  }

  if (v.audio.music) {
    // The track must be in the same workspace as the short (RLS hides other workspaces' tracks).
    const { data: track } = await auth.supabase
      .from("audio_tracks")
      .select("id, duration_seconds")
      .eq("id", v.audio.music.trackId)
      .eq("organization_id", (clip as { organization_id: string }).organization_id)
      .maybeSingle();
    if (!track) return { ok: false, error: "That music track no longer exists. Pick another." };
    if (v.audio.music.startAt >= Number((track as { duration_seconds: number | string }).duration_seconds)) {
      return { ok: false, error: "The music starts after the end of the song." };
    }
  }

  const { error } = await auth.supabase
    .from("clips")
    .update({
      title: v.title,
      start_seconds: v.startSeconds,
      end_seconds: v.endSeconds,
      target_duration: v.targetDuration,
      caption_template_id: v.captionTemplateId,
      caption_style: v.captionStyle,
      crop: v.crop,
      audio: v.audio,
    })
    .eq("id", v.clipId);
  if (error) {
    console.error("updateClip failed", error);
    return { ok: false, error: "Could not save your changes." };
  }
  return { ok: true };
}

/** Replaces a short's captions with the editor's version (timing is relative to the clip start). */
export async function saveCaptions(input: SaveCaptionsRequest): Promise<SaveResult> {
  const parsed = saveCaptionsRequestSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: parsed.error.issues[0]?.message ?? "Invalid captions." };
  const { clipId, segments } = parsed.data;
  const auth = await authorise();
  if (!auth.ok) return auth;

  const { data: clip } = await auth.supabase.from("clips").select("organization_id").eq("id", clipId).maybeSingle();
  if (!clip) return { ok: false, error: "Short not found." };
  const organizationId = (clip as { organization_id: string }).organization_id;

  const { error: deleteError } = await auth.supabase.from("captions").delete().eq("clip_id", clipId);
  if (deleteError) {
    console.error("saveCaptions delete failed", deleteError);
    return { ok: false, error: "Could not save the captions." };
  }
  if (segments.length === 0) return { ok: true };
  const { error } = await auth.supabase.from("captions").insert(
    segments.map((s, index) => ({
      organization_id: organizationId,
      clip_id: clipId,
      segment_index: index,
      start_seconds: s.start,
      end_seconds: s.end,
      text: s.text,
      words: s.words,
      voiceover: s.voiced,
      source: "manual",
    })),
  );
  if (error) {
    console.error("saveCaptions insert failed", error);
    return { ok: false, error: "Could not save the captions." };
  }
  return { ok: true };
}
