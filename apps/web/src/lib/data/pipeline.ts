import "server-only";

import { z } from "zod";
import {
  CLIP_DURATIONS,
  CLIP_STATUSES,
  HIGHLIGHT_CATEGORIES,
  JOB_STATUSES,
  JOB_TYPES,
  REVIEW_STATUSES,
  SIGNAL_AVAILABILITY,
  SIGNAL_TYPES,
  YOUTUBE_CONNECTION_STATUSES,
  type Clip,
  type HighlightCandidate,
  type ProcessingJob,
  type RetentionAnalysis,
  type SignalInputs,
  type VideoSignal,
  type YouTubeConnection,
} from "@cliprush/shared-types";
import {
  MOCK_CLIPS,
  MOCK_DISCOVERY,
  MOCK_HIGHLIGHTS,
  MOCK_JOBS,
  MOCK_RETENTION,
  MOCK_SIGNALS,
} from "@/lib/mock/data";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import type { Sourced } from "./projects";

/**
 * Pipeline data (jobs, signals, highlights, clips). Same contract as
 * ./projects.ts: real RLS-scoped queries when Supabase is configured, mock
 * data tagged `source: "mock"` otherwise. Reads cookies => render in <Suspense>.
 */

// Postgres numeric columns arrive as strings through PostgREST.
const numeric = z.union([z.number(), z.string()]).transform(Number);

const jobRowSchema = z.object({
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
});

function toJob(raw: unknown): ProcessingJob {
  const r = jobRowSchema.parse(raw);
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
  };
}

const JOB_COLUMNS =
  "id, project_id, type, status, progress, stage, attempts, max_attempts, error_message, queued_at, finished_at";

export async function listJobs(options: { projectId?: string; activeOnly?: boolean } = {}): Promise<
  Sourced<ProcessingJob[]>
> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) {
    let jobs = MOCK_JOBS;
    if (options.projectId) jobs = jobs.filter((j) => j.projectId === options.projectId);
    if (options.activeOnly) jobs = jobs.filter((j) => j.status !== "succeeded" && j.status !== "cancelled");
    return { source: "mock", data: jobs };
  }

  let query = supabase.from("processing_jobs").select(JOB_COLUMNS).order("created_at", { ascending: false }).limit(20);
  if (options.projectId) query = query.eq("project_id", options.projectId);
  if (options.activeOnly) query = query.in("status", ["queued", "running", "failed"]);
  const { data, error } = await query;
  if (error) throw new Error(`Failed to load jobs: ${error.message}`);
  return { source: "supabase", data: (data ?? []).map(toJob) };
}

const signalRowSchema = z.object({
  signal_type: z.enum(SIGNAL_TYPES),
  availability: z.enum(SIGNAL_AVAILABILITY),
  provider: z.string(),
  reason: z.string().nullable(),
});

export async function listSignals(projectId: string): Promise<Sourced<VideoSignal[]>> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return { source: "mock", data: MOCK_SIGNALS[projectId] ?? [] };

  const { data, error } = await supabase
    .from("video_signals")
    .select("signal_type, availability, provider, reason")
    .eq("project_id", projectId);
  if (error) throw new Error(`Failed to load signals: ${error.message}`);
  return {
    source: "supabase",
    data: (data ?? []).map((raw) => {
      const r = signalRowSchema.parse(raw);
      return { signal: r.signal_type, availability: r.availability, provider: r.provider, reason: r.reason };
    }),
  };
}

const candidateRowSchema = z.object({
  id: z.string(),
  project_id: z.string(),
  start_seconds: numeric,
  end_seconds: numeric,
  category: z.enum(HIGHLIGHT_CATEGORIES),
  title: z.string().nullable(),
  confidence: numeric.nullable(),
  evidence: z.array(z.string()).catch([]),
  review_status: z.enum(REVIEW_STATUSES),
  detector: z.string(),
  final_score: numeric.nullable(),
  discovery: z
    .object({
      peakSeconds: z.number(),
      mentions: z.number(),
      distinctAuthors: z.number(),
      engagement: z.number(),
      chapter: z.string().nullable(),
      breakdown: z.record(z.string(), z.number().nullable()),
      categorySource: z.string(),
    })
    .nullable()
    .catch(null),
  highlight_scores: z.array(z.object({ signal_type: z.enum(SIGNAL_TYPES), score: numeric.nullable() })),
});

export async function listHighlights(projectId: string): Promise<Sourced<HighlightCandidate[]>> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) {
    return {
      source: "mock",
      data: [...MOCK_HIGHLIGHTS, ...MOCK_DISCOVERY].filter((h) => h.projectId === projectId),
    };
  }

  const { data, error } = await supabase
    .from("highlight_candidates")
    .select(
      "id, project_id, start_seconds, end_seconds, category, title, confidence, evidence, review_status, detector, final_score, discovery, highlight_scores(signal_type, score)",
    )
    .eq("project_id", projectId)
    .order("final_score", { ascending: false, nullsFirst: false })
    .limit(200);
  if (error) throw new Error(`Failed to load highlights: ${error.message}`);
  return {
    source: "supabase",
    data: (data ?? []).map((raw) => {
      const r = candidateRowSchema.parse(raw);
      const signals: SignalInputs = {};
      for (const s of r.highlight_scores) signals[s.signal_type] = s.score;
      return {
        id: r.id,
        projectId: r.project_id,
        startSeconds: r.start_seconds,
        endSeconds: r.end_seconds,
        category: r.category,
        title: r.title ?? "Untitled moment",
        confidence: r.confidence ?? 0,
        evidence: r.evidence,
        signals,
        reviewStatus: r.review_status,
        detector: r.detector,
        finalScore: r.final_score,
        discovery: r.discovery,
      };
    }),
  };
}

const clipRowSchema = z.object({
  id: z.string(),
  project_id: z.string(),
  candidate_id: z.string().nullable(),
  title: z.string(),
  start_seconds: numeric,
  end_seconds: numeric,
  target_duration: z.literal(CLIP_DURATIONS),
  status: z.enum(CLIP_STATUSES),
  thumbnail_path: z.string().nullable(),
  created_at: z.string(),
  caption_templates: z.object({ key: z.string() }).nullable(),
});

function toClip(raw: unknown): Clip {
  const r = clipRowSchema.parse(raw);
  return {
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
  };
}

const CLIP_COLUMNS =
  "id, project_id, candidate_id, title, start_seconds, end_seconds, target_duration, status, thumbnail_path, created_at, caption_templates(key)";

export async function listClips(projectId?: string): Promise<Sourced<Clip[]>> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) {
    return { source: "mock", data: projectId ? MOCK_CLIPS.filter((c) => c.projectId === projectId) : MOCK_CLIPS };
  }
  let query = supabase.from("clips").select(CLIP_COLUMNS).order("created_at", { ascending: false }).limit(100);
  if (projectId) query = query.eq("project_id", projectId);
  const { data, error } = await query;
  if (error) throw new Error(`Failed to load clips: ${error.message}`);
  return { source: "supabase", data: (data ?? []).map(toClip) };
}

export async function getClip(clipId: string): Promise<Sourced<Clip | null>> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return { source: "mock", data: MOCK_CLIPS.find((c) => c.id === clipId) ?? null };
  if (!z.uuid().safeParse(clipId).success) return { source: "supabase", data: null };
  const { data, error } = await supabase.from("clips").select(CLIP_COLUMNS).eq("id", clipId).maybeSingle();
  if (error) throw new Error(`Failed to load clip: ${error.message}`);
  return { source: "supabase", data: data ? toClip(data) : null };
}

const retentionRowSchema = z.object({
  elapsed_ratio: numeric,
  timestamp_seconds: numeric,
  audience_watch_ratio: numeric,
  relative_retention_performance: numeric.nullable(),
  fetched_at: z.string(),
});

const spikeSchema = z.object({
  startSeconds: z.number(),
  endSeconds: z.number(),
  peakSeconds: z.number(),
  peakWatchRatio: z.number(),
  intensity: z.number(),
});

/**
 * Retention curve + detected replay spikes for a project (own channel only).
 * Returns null when no retention has been fetched.
 */
export async function getRetention(
  projectId: string,
  durationSeconds: number | null,
): Promise<Sourced<RetentionAnalysis | null>> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return { source: "mock", data: MOCK_RETENTION[projectId] ?? null };

  const [points, replay] = await Promise.all([
    supabase
      .from("retention_points")
      .select("elapsed_ratio, timestamp_seconds, audience_watch_ratio, relative_retention_performance, fetched_at")
      .eq("project_id", projectId)
      .order("elapsed_ratio", { ascending: true })
      .limit(500),
    supabase
      .from("video_signals")
      .select("summary")
      .eq("project_id", projectId)
      .eq("signal_type", "replay_intensity")
      .eq("provider", "youtube_analytics")
      .eq("availability", "available")
      .maybeSingle(),
  ]);
  if (points.error) throw new Error(`Failed to load retention: ${points.error.message}`);
  const rows = (points.data ?? []).map((r) => retentionRowSchema.parse(r));
  if (rows.length === 0) return { source: "supabase", data: null };

  const summary = z
    .object({ spikes: z.array(spikeSchema).catch([]) })
    .catch({ spikes: [] })
    .parse((replay.data as { summary?: unknown } | null)?.summary ?? {});
  const last = rows[rows.length - 1]!;
  return {
    source: "supabase",
    data: {
      durationSeconds: durationSeconds ?? last.timestamp_seconds,
      samples: rows.map((r) => ({
        seconds: r.timestamp_seconds,
        watchRatio: r.audience_watch_ratio,
        relativePerformance: r.relative_retention_performance,
      })),
      spikes: summary.spikes,
      fetchedAt: rows.reduce((latest, r) => (r.fetched_at > latest ? r.fetched_at : latest), rows[0]!.fetched_at),
    },
  };
}

const connectionRowSchema = z.object({
  id: z.string(),
  channel_id: z.string(),
  channel_title: z.string().nullable(),
  status: z.enum(YOUTUBE_CONNECTION_STATUSES),
  last_synced_at: z.string().nullable(),
  last_error: z.string().nullable(),
});

export async function listYouTubeConnections(): Promise<Sourced<YouTubeConnection[]>> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return { source: "mock", data: [] };
  const { data, error } = await supabase
    .from("youtube_connections")
    .select("id, channel_id, channel_title, status, last_synced_at, last_error")
    .order("created_at", { ascending: true });
  if (error) throw new Error(`Failed to load YouTube connections: ${error.message}`);
  return {
    source: "supabase",
    data: (data ?? []).map((raw) => {
      const r = connectionRowSchema.parse(raw);
      return {
        id: r.id,
        channelId: r.channel_id,
        channelTitle: r.channel_title,
        status: r.status,
        lastSyncedAt: r.last_synced_at,
        lastError: r.last_error,
      };
    }),
  };
}
