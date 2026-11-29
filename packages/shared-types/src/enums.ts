/**
 * Canonical enum values.
 *
 * These lists MUST stay in sync with:
 *   - the Postgres enum types in supabase/migrations/*_initial_schema.sql
 *   - apps/worker/app/domain/enums.py
 *
 * apps/worker/tests/test_contract_sync.py parses this file and fails if the
 * Python enums drift from it.
 */

export const ORG_ROLES = ["owner", "admin", "member"] as const;
export type OrgRole = (typeof ORG_ROLES)[number];

export const PROJECT_STATUSES = [
  "draft",
  "awaiting_source",
  "processing",
  "ready_for_review",
  "exporting",
  "completed",
  "failed",
  "archived",
] as const;
export type ProjectStatus = (typeof PROJECT_STATUSES)[number];

export const JOB_TYPES = [
  "diagnostic",
  "metadata_fetch",
  "retention_fetch",
  "media_extract",
  "ai_analysis",
  "highlight_scoring",
  "clip_render",
  "caption_generate",
  "export_bundle",
  "public_discovery",
  "highlight_detect",
  "script_generate",
] as const;
export type JobType = (typeof JOB_TYPES)[number];

export const JOB_STATUSES = ["queued", "running", "succeeded", "failed", "cancelled"] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];

export const SIGNAL_TYPES = [
  "replay_intensity",
  "visual_excitement",
  "audio_excitement",
  "audience_retention",
  "dialogue_context",
] as const;
export type SignalType = (typeof SIGNAL_TYPES)[number];

export const SIGNAL_AVAILABILITY = ["available", "unavailable", "error"] as const;
export type SignalAvailability = (typeof SIGNAL_AVAILABILITY)[number];

export const HIGHLIGHT_CATEGORIES = [
  "police_chase",
  "car_crash",
  "explosion",
  "combat",
  "funny_npc",
  "unexpected_event",
  "exciting_reaction",
  "other",
] as const;
export type HighlightCategory = (typeof HIGHLIGHT_CATEGORIES)[number];

export const REVIEW_STATUSES = ["pending", "approved", "rejected"] as const;
export type ReviewStatus = (typeof REVIEW_STATUSES)[number];

export const CLIP_STATUSES = ["draft", "rendering", "rendered", "failed"] as const;
export type ClipStatus = (typeof CLIP_STATUSES)[number];

export const CLIP_DURATIONS = [15, 30, 45, 60] as const;
export type ClipDuration = (typeof CLIP_DURATIONS)[number];

export const SOURCE_VIDEO_STATUSES = ["pending_upload", "uploaded", "probing", "ready", "failed"] as const;
export type SourceVideoStatus = (typeof SOURCE_VIDEO_STATUSES)[number];

export const RIGHTS_BASES = ["own_content", "licensed", "written_permission"] as const;
export type RightsBasis = (typeof RIGHTS_BASES)[number];

export const EXPORT_KINDS = ["single", "batch_zip"] as const;
export type ExportKind = (typeof EXPORT_KINDS)[number];

export const EXPORT_STATUSES = ["queued", "processing", "ready", "failed", "expired"] as const;
export type ExportStatus = (typeof EXPORT_STATUSES)[number];
