import "server-only";

import { z } from "zod";
import { PROJECT_STATUSES, type Project, type YouTubeVideoSummary } from "@cliprush/shared-types";
import { getMockProject, MOCK_PROJECTS } from "@/lib/mock/data";
import { createSupabaseServerClient } from "@/lib/supabase/server";

/**
 * Projects data access layer.
 *
 * With Supabase configured, reads go through the user's session and RLS.
 * Without it (demo mode), the mock projects are returned and tagged
 * `source: "mock"` so pages can show the sample-data banner. The two are
 * never mixed in one response.
 *
 * Reads cookies, so callers must render inside <Suspense>.
 */

export type DataSource = "supabase" | "mock";
export interface Sourced<T> {
  source: DataSource;
  data: T;
}

const PROJECT_COLUMNS = `
  id, organization_id, title, status, youtube_video_id, youtube_metadata,
  youtube_connection_id, created_at, updated_at,
  source_videos(count), highlight_candidates(count), clips(count)
`;

const countSchema = z.array(z.object({ count: z.number() })).transform((rows) => rows[0]?.count ?? 0);

const youtubeMetadataSchema = z.object({
  videoId: z.string(),
  title: z.string(),
  channelTitle: z.string(),
  durationSeconds: z.number().nonnegative(),
  publishedAt: z.string(),
  thumbnailUrl: z.string().nullable(),
}) satisfies z.ZodType<YouTubeVideoSummary>;

const projectRowSchema = z.object({
  id: z.string(),
  organization_id: z.string(),
  title: z.string(),
  status: z.enum(PROJECT_STATUSES),
  youtube_video_id: z.string().nullable(),
  youtube_metadata: z.unknown(),
  youtube_connection_id: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
  // Upload rows count as authorised once registered (rights are attested on insert).
  source_videos: countSchema,
  highlight_candidates: countSchema,
  clips: countSchema,
});

function toProject(raw: unknown): Project {
  const row = projectRowSchema.parse(raw);
  const metadata = youtubeMetadataSchema.safeParse(row.youtube_metadata);
  return {
    id: row.id,
    organizationId: row.organization_id,
    title: row.title,
    status: row.status,
    youtubeVideoId: row.youtube_video_id,
    youtube: metadata.success ? metadata.data : null,
    hasAuthorizedSource: row.source_videos > 0,
    isOwnChannel: row.youtube_connection_id !== null,
    highlightCount: row.highlight_candidates,
    clipCount: row.clips,
    createdAt: row.created_at,
    updatedAt: row.updated_at,
  };
}

export async function listProjects(): Promise<Sourced<Project[]>> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return { source: "mock", data: MOCK_PROJECTS };

  const { data, error } = await supabase
    .from("projects")
    .select(PROJECT_COLUMNS)
    .order("created_at", { ascending: false })
    .limit(100);
  if (error) throw new Error(`Failed to load projects: ${error.message}`);
  return { source: "supabase", data: (data ?? []).map(toProject) };
}

export async function getProject(id: string): Promise<Sourced<Project | null>> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return { source: "mock", data: getMockProject(id) ?? null };

  if (!z.uuid().safeParse(id).success) return { source: "supabase", data: null };

  const { data, error } = await supabase.from("projects").select(PROJECT_COLUMNS).eq("id", id).maybeSingle();
  if (error) throw new Error(`Failed to load project: ${error.message}`);
  return { source: "supabase", data: data ? toProject(data) : null };
}
