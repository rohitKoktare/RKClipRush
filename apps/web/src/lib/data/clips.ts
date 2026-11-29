import "server-only";

import { z } from "zod";
import {
  JOB_STATUSES,
  JOB_TYPES,
  SOURCE_VIDEO_STATUSES,
  type AudioTrack,
  type CaptionSegment,
  type ClipDetail,
  type ProcessingJob,
  type SourceVideo,
} from "@cliprush/shared-types";
import { captionStyleSchema, type CaptionStyle } from "@cliprush/api-contracts";
import { CAPTION_PRESETS } from "@/lib/captions/presets";
import { evenWords } from "@/lib/captions/segments";
import { MOCK_CAPTION_TEXT, MOCK_CLIPS } from "@/lib/mock/data";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import type { Sourced } from "./projects";

/**
 * Source videos, clip details, captions, caption templates and signed storage URLs.
 * Same contract as ./projects.ts: real RLS-scoped reads when Supabase is configured,
 * labelled mock data otherwise. Reads cookies => render inside <Suspense>.
 */

const num = z.union([z.number(), z.string()]).transform(Number);

const sourceSchema = z.object({
  id: z.string(),
  project_id: z.string(),
  status: z.enum(SOURCE_VIDEO_STATUSES),
  original_filename: z.string().nullable(),
  storage_path: z.string(),
  size_bytes: num.nullable(),
  duration_seconds: num.nullable(),
  width: z.number().nullable(),
  height: z.number().nullable(),
  fps: num.nullable(),
  error_message: z.string().nullable(),
  created_at: z.string(),
});

export async function listSourceVideos(projectId: string): Promise<Sourced<SourceVideo[]>> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return { source: "mock", data: [] };
  const { data, error } = await supabase
    .from("source_videos")
    .select("id, project_id, status, original_filename, storage_path, size_bytes, duration_seconds, width, height, fps, error_message, created_at")
    .eq("project_id", projectId)
    .order("created_at", { ascending: false })
    .limit(20);
  if (error) throw new Error(`Failed to load source videos: ${error.message}`);
  return {
    source: "supabase",
    data: (data ?? []).map((raw) => {
      const r = sourceSchema.parse(raw);
      return {
        id: r.id,
        projectId: r.project_id,
        status: r.status,
        originalFilename: r.original_filename,
        storagePath: r.storage_path,
        sizeBytes: r.size_bytes,
        durationSeconds: r.duration_seconds,
        width: r.width,
        height: r.height,
        fps: r.fps,
        errorMessage: r.error_message,
        createdAt: r.created_at,
      };
    }),
  };
}

const cropSchema = z
  .object({ mode: z.enum(["fill", "balanced", "fit"]).catch("fill"), centerX: z.number().min(0).max(1).catch(0.5) })
  .catch({ mode: "fill", centerX: 0.5 });

const clipSchema = z.object({
  id: z.string(),
  project_id: z.string(),
  candidate_id: z.string().nullable(),
  source_video_id: z.string().nullable(),
  title: z.string(),
  start_seconds: num,
  end_seconds: num,
  target_duration: z.union([z.literal(15), z.literal(30), z.literal(45), z.literal(60)]),
  status: z.enum(["draft", "rendering", "rendered", "failed"]),
  caption_template_id: z.string().nullable(),
  caption_style: z.record(z.string(), z.unknown()).catch({}),
  crop: cropSchema,
  audio: z.record(z.string(), z.unknown()).catch({}),
  storage_path: z.string().nullable(),
  thumbnail_path: z.string().nullable(),
  error_message: z.string().nullable(),
  output_fps: z.number().nullable(),
  created_at: z.string(),
  caption_templates: z.object({ key: z.string() }).nullable(),
});

const CLIP_DETAIL_COLUMNS =
  "id, project_id, candidate_id, source_video_id, title, start_seconds, end_seconds, target_duration, status, caption_template_id, caption_style, crop, audio, storage_path, thumbnail_path, error_message, output_fps, created_at, caption_templates(key)";

export async function getClipDetail(clipId: string): Promise<Sourced<ClipDetail | null>> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) {
    const clip = MOCK_CLIPS.find((c) => c.id === clipId);
    return {
      source: "mock",
      data: clip
        ? {
            ...clip,
            sourceVideoId: null,
            captionTemplateId: null,
            captionStyle: {},
            crop: { mode: "fill", centerX: 0.5 },
            audio: {},
            storagePath: null,
            errorMessage: null,
            outputFps: null,
          }
        : null,
    };
  }
  if (!z.uuid().safeParse(clipId).success) return { source: "supabase", data: null };
  const { data, error } = await supabase.from("clips").select(CLIP_DETAIL_COLUMNS).eq("id", clipId).maybeSingle();
  if (error) throw new Error(`Failed to load clip: ${error.message}`);
  if (!data) return { source: "supabase", data: null };
  const r = clipSchema.parse(data);
  return {
    source: "supabase",
    data: {
      id: r.id,
      projectId: r.project_id,
      candidateId: r.candidate_id,
      title: r.title,
      startSeconds: r.start_seconds,
      endSeconds: r.end_seconds,
      targetDuration: r.target_duration,
      status: r.status,
      captionPresetKey: r.caption_templates?.key ?? "bold-pop",
      createdAt: r.created_at,
      thumbnailPath: r.thumbnail_path,
      sourceVideoId: r.source_video_id,
      captionTemplateId: r.caption_template_id,
      captionStyle: r.caption_style,
      crop: r.crop,
      audio: r.audio,
      storagePath: r.storage_path,
      errorMessage: r.error_message,
      outputFps: r.output_fps,
    },
  };
}

const wordSchema = z.object({ word: z.string(), start: num, end: num });
const captionRowSchema = z.object({
  start_seconds: num,
  end_seconds: num,
  text: z.string(),
  words: z.array(wordSchema).catch([]),
  voiceover: z.boolean().catch(false),
});

export async function listCaptions(clipId: string, duration: number): Promise<CaptionSegment[]> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return [{ start: 0.3, end: Math.min(duration, 4), text: MOCK_CAPTION_TEXT, words: evenWords(MOCK_CAPTION_TEXT, 0.3, Math.min(duration, 4)) }];
  const { data, error } = await supabase
    .from("captions")
    .select("start_seconds, end_seconds, text, words, voiceover")
    .eq("clip_id", clipId)
    .order("segment_index", { ascending: true })
    .limit(500);
  if (error) throw new Error(`Failed to load captions: ${error.message}`);
  return (data ?? []).map((raw) => {
    const r = captionRowSchema.parse(raw);
    return { start: r.start_seconds, end: r.end_seconds, text: r.text, words: r.words, voiced: r.voiceover };
  });
}

export interface CaptionTemplate {
  id: string;
  key: string;
  name: string;
  style: CaptionStyle;
  /** True for the built-in presets; false for templates the workspace saved. */
  isSystem: boolean;
}

/** System presets and the workspace's own templates. Demo mode falls back to the built-in presets. */
export async function listCaptionTemplates(): Promise<Sourced<CaptionTemplate[]>> {
  const supabase = await createSupabaseServerClient();
  const builtIn = CAPTION_PRESETS.map((p) => ({ id: p.key, key: p.key, name: p.name, style: p.style, isSystem: true }));
  if (!supabase) return { source: "mock", data: builtIn };
  const { data, error } = await supabase
    .from("caption_templates")
    .select("id, key, name, style, is_system")
    .order("created_at", { ascending: true });
  if (error) throw new Error(`Failed to load caption templates: ${error.message}`);
  const templates = (data ?? []).flatMap((raw) => {
    const r = z
      .object({ id: z.string(), key: z.string(), name: z.string(), style: captionStyleSchema, is_system: z.boolean() })
      .safeParse(raw);
    return r.success ? [{ id: r.data.id, key: r.data.key, name: r.data.name, style: r.data.style, isSystem: r.data.is_system }] : [];
  });
  return { source: "supabase", data: templates.length > 0 ? templates : builtIn };
}

const jobSchema = z.object({
  id: z.string(),
  project_id: z.string().nullable(),
  type: z.enum(JOB_TYPES),
  status: z.enum(JOB_STATUSES),
  progress: z.number(),
  stage: z.string().nullable(),
  attempts: z.number(),
  max_attempts: z.number(),
  error_message: z.string().nullable(),
  queued_at: z.string(),
  finished_at: z.string().nullable(),
  result: z.unknown().optional(),
});

/** Latest caption/render/script jobs for one clip, newest first. */
export async function listClipJobs(clipId: string): Promise<ProcessingJob[]> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return [];
  const { data, error } = await supabase
    .from("processing_jobs")
    .select("id, project_id, type, status, progress, stage, attempts, max_attempts, error_message, queued_at, finished_at, result")
    .eq("payload->>clipId", clipId)
    .in("type", ["caption_generate", "clip_render", "script_generate"])
    .order("created_at", { ascending: false })
    .limit(9);
  if (error) throw new Error(`Failed to load jobs: ${error.message}`);
  return (data ?? []).map((raw) => {
    const r = jobSchema.parse(raw);
    return {
      id: r.id,
      projectId: r.project_id ?? "",
      type: r.type,
      status: r.status,
      progress: r.progress,
      stage: r.stage,
      attempts: r.attempts,
      maxAttempts: r.max_attempts,
      errorMessage: r.error_message,
      queuedAt: r.queued_at,
      finishedAt: r.finished_at,
      result: r.result,
    };
  });
}

/**
 * Short-lived signed URL for a private storage object (RLS decides who may read it).
 * `download` makes the browser save the file under that name instead of playing it.
 */
export async function signedStorageUrl(
  bucket: "source-videos" | "clip-renders" | "audio-tracks" | "exports",
  path: string | null,
  seconds = 3600,
  download?: string,
): Promise<string | null> {
  if (!path) return null;
  const supabase = await createSupabaseServerClient();
  if (!supabase) return null;
  const { data, error } = await supabase.storage
    .from(bucket)
    .createSignedUrl(path, seconds, download ? { download } : undefined);
  return error || !data ? null : data.signedUrl;
}

const audioTrackSchema = z.object({
  id: z.string(),
  title: z.string(),
  storage_path: z.string(),
  duration_seconds: num,
  size_bytes: num.nullable(),
  created_at: z.string(),
});

export interface AudioTrackWithUrl extends AudioTrack {
  /** Short-lived signed URL, for the editor's preview. */
  url: string | null;
}

/** The workspace's music library, newest first, each with a signed URL for previewing. */
export async function listAudioTracks(organizationId: string): Promise<AudioTrackWithUrl[]> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return [];
  const { data, error } = await supabase
    .from("audio_tracks")
    .select("id, title, storage_path, duration_seconds, size_bytes, created_at")
    .eq("organization_id", organizationId)
    .order("created_at", { ascending: false })
    .limit(100);
  if (error) throw new Error(`Failed to load music: ${error.message}`);
  const rows = (data ?? []).map((raw) => audioTrackSchema.parse(raw));
  if (rows.length === 0) return [];
  const { data: signed } = await supabase.storage.from("audio-tracks").createSignedUrls(
    rows.map((r) => r.storage_path),
    3600,
  );
  const urls = new Map((signed ?? []).map((s) => [s.path, s.signedUrl]));
  return rows.map((r) => ({
    id: r.id,
    title: r.title,
    durationSeconds: r.duration_seconds,
    sizeBytes: r.size_bytes,
    createdAt: r.created_at,
    url: urls.get(r.storage_path) ?? null,
  }));
}
