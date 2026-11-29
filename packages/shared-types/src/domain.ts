import type {
  ClipDuration,
  ClipStatus,
  HighlightCategory,
  JobStatus,
  JobType,
  ProjectStatus,
  ReviewStatus,
  SignalAvailability,
  SourceVideoStatus,
  SignalType,
} from "./enums";
import type { SignalInputs } from "./scoring";

/**
 * Application-level domain shapes (camelCase). Database rows are snake_case;
 * mapping happens in the data access layer. Columns that only matter to the
 * worker (storage paths, tokens, payloads) are intentionally omitted.
 */

export interface YouTubeVideoSummary {
  videoId: string;
  title: string;
  channelTitle: string;
  durationSeconds: number;
  publishedAt: string;
  thumbnailUrl: string | null;
}

export interface Project {
  id: string;
  organizationId: string;
  title: string;
  status: ProjectStatus;
  youtubeVideoId: string | null;
  /** Null until metadata has been fetched from the YouTube Data API. */
  youtube: YouTubeVideoSummary | null;
  /** True once an authorised source file has been uploaded. */
  hasAuthorizedSource: boolean;
  /** True when the video belongs to the user's connected channel (enables retention analytics). */
  isOwnChannel: boolean;
  highlightCount: number;
  clipCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface ProcessingJob {
  id: string;
  projectId: string;
  type: JobType;
  status: JobStatus;
  progress: number;
  stage: string | null;
  attempts: number;
  maxAttempts: number;
  errorMessage: string | null;
  queuedAt: string;
  finishedAt: string | null;
  /** The job's result payload, when it is read (for example a drafted script). */
  result?: unknown;
}

export interface VideoSignal {
  signal: SignalType;
  availability: SignalAvailability;
  provider: string;
  /** Human-readable reason, required when availability is not "available". */
  reason: string | null;
}

export interface HighlightCandidate {
  id: string;
  projectId: string;
  startSeconds: number;
  endSeconds: number;
  category: HighlightCategory;
  title: string;
  /** Model/classifier confidence for the category, in [0, 1]. */
  confidence: number;
  evidence: string[];
  signals: SignalInputs;
  reviewStatus: ReviewStatus;
  /** "comment_timestamps" for Public Video Discovery; otherwise a media-analysis detector. */
  detector?: string;
  /** Final weighted score in [0, 1] when stored on the candidate itself (discovery). */
  finalScore?: number | null;
  discovery?: DiscoveryDetails | null;
}

/** Audience-interest details for a moment found through public comments and chapters. */
export interface DiscoveryDetails {
  peakSeconds: number;
  mentions: number;
  distinctAuthors: number;
  engagement: number;
  chapter: string | null;
  /** Per-signal scores in [0, 1]; null means the signal had no data and was excluded. */
  breakdown: Record<string, number | null>;
  categorySource: string;
}

/** A source video file the user uploaded and attested they may use. */
export interface SourceVideo {
  id: string;
  projectId: string;
  status: SourceVideoStatus;
  originalFilename: string | null;
  /** Path in the source-videos bucket. Private; only used to create signed URLs on the server. */
  storagePath: string | null;
  sizeBytes: number | null;
  durationSeconds: number | null;
  width: number | null;
  height: number | null;
  fps: number | null;
  errorMessage: string | null;
  createdAt: string;
}

/** A music track in the workspace's library (shared by all its projects). */
export interface AudioTrack {
  id: string;
  title: string;
  durationSeconds: number;
  sizeBytes: number | null;
  createdAt: string;
}

/** One caption segment. Times are seconds relative to the start of the clip. */
export interface CaptionWord {
  word: string;
  start: number;
  end: number;
}
export interface CaptionSegment {
  start: number;
  end: number;
  text: string;
  words: CaptionWord[];
  /** True when the voiceover should speak this line. Missing means false. */
  voiced?: boolean;
}

export interface Clip {
  id: string;
  projectId: string;
  candidateId: string | null;
  title: string;
  startSeconds: number;
  endSeconds: number;
  targetDuration: ClipDuration;
  status: ClipStatus;
  captionPresetKey: string;
  createdAt: string;
  /** Storage path of the rendered short's thumbnail, when rendered. */
  thumbnailPath?: string | null;
}

/** Everything the clip editor needs beyond the list view. */
export interface ClipDetail extends Clip {
  sourceVideoId: string | null;
  captionTemplateId: string | null;
  /** Per-clip caption style overrides on top of the template style. */
  captionStyle: Record<string, unknown>;
  crop: { mode: "fill" | "balanced" | "fit"; centerX: number };
  /** Raw audio mix (clips.audio); read it with readAudioSettings from @cliprush/api-contracts. */
  audio: Record<string, unknown>;
  storagePath: string | null;
  errorMessage: string | null;
  outputFps: number | null;
}

/** One point of the audience-retention curve (YouTube Analytics, own channel only). */
export interface RetentionSample {
  /** End of the slice this point describes, in seconds from the start of the video. */
  seconds: number;
  /** audienceWatchRatio; above 1 means the slice was rewatched. */
  watchRatio: number;
  /** relativeRetentionPerformance in [0, 1] vs similar-length videos, if reported. */
  relativePerformance: number | null;
}

/** A segment watched unusually often relative to the surrounding trend. */
export interface ReplaySpike {
  startSeconds: number;
  endSeconds: number;
  peakSeconds: number;
  peakWatchRatio: number;
  /** Heuristic strength in [0, 1]; feeds the replay_intensity signal. */
  intensity: number;
}

export interface RetentionAnalysis {
  durationSeconds: number;
  samples: RetentionSample[];
  spikes: ReplaySpike[];
  fetchedAt: string | null;
}

export const YOUTUBE_CONNECTION_STATUSES = ["active", "revoked", "error"] as const;
export type YouTubeConnectionStatus = (typeof YOUTUBE_CONNECTION_STATUSES)[number];

export interface YouTubeConnection {
  id: string;
  channelId: string;
  channelTitle: string | null;
  status: YouTubeConnectionStatus;
  lastSyncedAt: string | null;
  lastError: string | null;
}
