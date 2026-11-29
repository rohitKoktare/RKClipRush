import type {
  ClipStatus,
  HighlightCategory,
  JobStatus,
  JobType,
  ProjectStatus,
  ReviewStatus,
} from "@cliprush/shared-types";

export type Tone = "neutral" | "info" | "success" | "warning" | "danger" | "primary";

export const PROJECT_STATUS_META: Record<ProjectStatus, { label: string; tone: Tone }> = {
  draft: { label: "Draft", tone: "neutral" },
  awaiting_source: { label: "Awaiting source", tone: "warning" },
  processing: { label: "Processing", tone: "info" },
  ready_for_review: { label: "Ready for review", tone: "primary" },
  exporting: { label: "Exporting", tone: "info" },
  completed: { label: "Completed", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  archived: { label: "Archived", tone: "neutral" },
};

export const JOB_STATUS_META: Record<JobStatus, { label: string; tone: Tone }> = {
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Running", tone: "info" },
  succeeded: { label: "Succeeded", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const JOB_TYPE_LABELS: Record<JobType, string> = {
  diagnostic: "Worker diagnostic",
  metadata_fetch: "Fetch YouTube metadata",
  retention_fetch: "Replay intelligence",
  media_extract: "Process source video",
  highlight_detect: "Find moments in the video",
  script_generate: "Write voiceover script",
  ai_analysis: "AI highlight detection",
  highlight_scoring: "Highlight scoring",
  clip_render: "Clip rendering",
  caption_generate: "Caption generation",
  export_bundle: "Export bundle",
  public_discovery: "Public video discovery",
};

export const CLIP_STATUS_META: Record<ClipStatus, { label: string; tone: Tone }> = {
  draft: { label: "Draft", tone: "neutral" },
  rendering: { label: "Rendering", tone: "info" },
  rendered: { label: "Rendered", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
};

export const REVIEW_STATUS_META: Record<ReviewStatus, { label: string; tone: Tone }> = {
  pending: { label: "Pending review", tone: "neutral" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Rejected", tone: "danger" },
};

export const CATEGORY_LABELS: Record<HighlightCategory, string> = {
  police_chase: "Police chase",
  car_crash: "Car crash",
  explosion: "Explosion",
  combat: "Combat",
  funny_npc: "Funny NPC",
  unexpected_event: "Unexpected event",
  exciting_reaction: "Exciting reaction",
  other: "Other",
};
