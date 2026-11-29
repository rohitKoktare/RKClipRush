/**
 * ============================================================================
 *  MOCK DATA: for UI development only.
 * ============================================================================
 *
 * Nothing in this file comes from YouTube, Supabase, or the worker. Pages
 * that render it show <MockDataBanner />. When a real data source lands,
 * replace the import in the page with the data access function and delete
 * the corresponding export here. Do not import this from route handlers,
 * server actions, or the worker contract.
 *
 * Video IDs are deliberately fake ("MOCK…") and are never embedded.
 * Timestamps are fixed strings so rendering never reads the clock.
 */
import { formatTimestamp } from "@/lib/format";
import type {
  Clip,
  HighlightCandidate,
  ProcessingJob,
  Project,
  RetentionAnalysis,
  VideoSignal,
} from "@cliprush/shared-types";

const ORG_ID = "00000000-0000-4000-8000-000000000001";

export const MOCK_PROJECTS: Project[] = [
  {
    id: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501",
    organizationId: ORG_ID,
    title: "GTA 6 Day One: Vice City heist stream",
    status: "ready_for_review",
    youtubeVideoId: "MOCKgta6a01",
    youtube: {
      videoId: "MOCKgta6a01",
      title: "GTA 6 LIVE: Vice City heist (4 hour stream)",
      channelTitle: "Your Channel",
      durationSeconds: 14_520,
      publishedAt: "2026-11-21T18:00:00Z",
      thumbnailUrl: null,
    },
    hasAuthorizedSource: true,
    isOwnChannel: true,
    highlightCount: 6,
    clipCount: 3,
    createdAt: "2026-11-22T09:12:00Z",
    updatedAt: "2026-11-22T11:40:00Z",
  },
  {
    id: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e502",
    organizationId: ORG_ID,
    title: "Leonida police chase marathon",
    status: "processing",
    youtubeVideoId: "MOCKgta6a02",
    youtube: {
      videoId: "MOCKgta6a02",
      title: "5 star wanted level for 3 hours straight",
      channelTitle: "Your Channel",
      durationSeconds: 10_860,
      publishedAt: "2026-11-25T20:30:00Z",
      thumbnailUrl: null,
    },
    hasAuthorizedSource: true,
    isOwnChannel: true,
    highlightCount: 0,
    clipCount: 0,
    createdAt: "2026-11-26T08:02:00Z",
    updatedAt: "2026-11-26T08:20:00Z",
  },
  {
    id: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e503",
    organizationId: ORG_ID,
    title: "Collab stream reference (metadata only)",
    status: "awaiting_source",
    youtubeVideoId: "MOCKgta6a03",
    youtube: {
      videoId: "MOCKgta6a03",
      title: "Duo chaos in Port Gellhorn",
      channelTitle: "Another Creator",
      durationSeconds: 7_420,
      publishedAt: "2026-11-24T16:00:00Z",
      thumbnailUrl: null,
    },
    hasAuthorizedSource: false,
    isOwnChannel: false,
    highlightCount: 0,
    clipCount: 0,
    createdAt: "2026-11-27T13:45:00Z",
    updatedAt: "2026-11-27T13:45:00Z",
  },
  {
    id: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e504",
    organizationId: ORG_ID,
    title: "Stunt jumps & explosions compilation",
    status: "failed",
    youtubeVideoId: "MOCKgta6a04",
    youtube: {
      videoId: "MOCKgta6a04",
      title: "Every stunt jump in Vice City",
      channelTitle: "Your Channel",
      durationSeconds: 5_400,
      publishedAt: "2026-11-18T19:00:00Z",
      thumbnailUrl: null,
    },
    hasAuthorizedSource: true,
    isOwnChannel: true,
    highlightCount: 0,
    clipCount: 0,
    createdAt: "2026-11-19T10:00:00Z",
    updatedAt: "2026-11-19T10:31:00Z",
  },
];

export const MOCK_JOBS: ProcessingJob[] = [
  {
    id: "b1000000-0000-4000-8000-000000000001",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e502",
    type: "media_extract",
    status: "running",
    progress: 64,
    stage: "Extracting frames (1 fps)",
    attempts: 1,
    maxAttempts: 3,
    errorMessage: null,
    queuedAt: "2026-11-26T08:03:00Z",
    finishedAt: null,
  },
  {
    id: "b1000000-0000-4000-8000-000000000002",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e502",
    type: "retention_fetch",
    status: "queued",
    progress: 0,
    stage: null,
    attempts: 0,
    maxAttempts: 3,
    errorMessage: null,
    queuedAt: "2026-11-26T08:03:00Z",
    finishedAt: null,
  },
  {
    id: "b1000000-0000-4000-8000-000000000003",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501",
    type: "highlight_scoring",
    status: "succeeded",
    progress: 100,
    stage: "Done",
    attempts: 1,
    maxAttempts: 3,
    errorMessage: null,
    queuedAt: "2026-11-22T11:30:00Z",
    finishedAt: "2026-11-22T11:39:00Z",
  },
  {
    id: "b1000000-0000-4000-8000-000000000004",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e504",
    type: "media_extract",
    status: "failed",
    progress: 12,
    stage: "Probing source",
    attempts: 3,
    maxAttempts: 3,
    errorMessage: "ffprobe could not read the uploaded file (unsupported codec).",
    queuedAt: "2026-11-19T10:01:00Z",
    finishedAt: "2026-11-19T10:31:00Z",
  },
];

export const MOCK_SIGNALS: Record<string, VideoSignal[]> = {
  "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501": [
    { signal: "replay_intensity", availability: "available", provider: "youtube_analytics", reason: null },
    { signal: "audience_retention", availability: "available", provider: "youtube_analytics", reason: null },
    { signal: "visual_excitement", availability: "available", provider: "mock_vision", reason: null },
    { signal: "audio_excitement", availability: "available", provider: "audio_rms", reason: null },
    { signal: "dialogue_context", availability: "available", provider: "whisper", reason: null },
  ],
  "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e503": [
    {
      signal: "replay_intensity",
      availability: "unavailable",
      provider: "youtube_analytics",
      reason: "Not your channel. The public Data API does not expose replay timestamps.",
    },
    {
      signal: "audience_retention",
      availability: "unavailable",
      provider: "youtube_analytics",
      reason: "Retention analytics are only available for videos on a connected channel.",
    },
    {
      signal: "visual_excitement",
      availability: "unavailable",
      provider: "vision",
      reason: "No authorised source file uploaded.",
    },
    {
      signal: "audio_excitement",
      availability: "unavailable",
      provider: "audio_rms",
      reason: "No authorised source file uploaded.",
    },
    {
      signal: "dialogue_context",
      availability: "unavailable",
      provider: "whisper",
      reason: "No authorised source file uploaded.",
    },
  ],
};

export const MOCK_HIGHLIGHTS: HighlightCandidate[] = [
  {
    id: "c2000000-0000-4000-8000-000000000001",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501",
    startSeconds: 3_912,
    endSeconds: 3_951,
    category: "police_chase",
    title: "Bridge escape with 5-star wanted level",
    confidence: 0.91,
    evidence: ["Sirens and helicopter audio", "Rapid scene changes", "Retention 1.8x channel average"],
    signals: {
      replay_intensity: 0.94,
      visual_excitement: 0.88,
      audio_excitement: 0.82,
      audience_retention: 0.9,
      dialogue_context: 0.6,
    },
    reviewStatus: "approved",
  },
  {
    id: "c2000000-0000-4000-8000-000000000002",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501",
    startSeconds: 8_105,
    endSeconds: 8_131,
    category: "explosion",
    title: "Tanker explosion chain reaction",
    confidence: 0.86,
    evidence: ["Large brightness spike", "Loud transient audio", "Streamer reaction: \"NO WAY\""],
    signals: {
      replay_intensity: 0.71,
      visual_excitement: 0.95,
      audio_excitement: 0.93,
      audience_retention: 0.66,
      dialogue_context: 0.72,
    },
    reviewStatus: "approved",
  },
  {
    id: "c2000000-0000-4000-8000-000000000003",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501",
    startSeconds: 1_244,
    endSeconds: 1_290,
    category: "funny_npc",
    title: "NPC argues with a parked car",
    confidence: 0.74,
    evidence: ["Sustained laughter", "Dialogue keyword: \"what is he doing\""],
    signals: {
      replay_intensity: 0.62,
      visual_excitement: 0.31,
      audio_excitement: 0.58,
      audience_retention: 0.7,
      dialogue_context: 0.93,
    },
    reviewStatus: "pending",
  },
  {
    id: "c2000000-0000-4000-8000-000000000004",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501",
    startSeconds: 11_020,
    endSeconds: 11_048,
    category: "car_crash",
    title: "Head-on crash during street race",
    confidence: 0.81,
    evidence: ["Impact sound", "Camera shake"],
    signals: {
      replay_intensity: null,
      visual_excitement: 0.84,
      audio_excitement: 0.77,
      audience_retention: null,
      dialogue_context: 0.35,
    },
    reviewStatus: "pending",
  },
  {
    id: "c2000000-0000-4000-8000-000000000005",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501",
    startSeconds: 6_300,
    endSeconds: 6_342,
    category: "combat",
    title: "Rooftop shootout",
    confidence: 0.68,
    evidence: ["Gunfire audio pattern", "Muzzle flash frames"],
    signals: {
      replay_intensity: 0.45,
      visual_excitement: 0.72,
      audio_excitement: 0.69,
      audience_retention: 0.5,
      dialogue_context: 0.2,
    },
    reviewStatus: "pending",
  },
  {
    id: "c2000000-0000-4000-8000-000000000006",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501",
    startSeconds: 13_870,
    endSeconds: 13_884,
    category: "unexpected_event",
    title: "Plane lands on the highway",
    confidence: 0.52,
    evidence: ["Unusual object detected"],
    signals: {
      replay_intensity: 0.3,
      visual_excitement: 0.6,
      audio_excitement: 0.25,
      audience_retention: 0.28,
      dialogue_context: 0.1,
    },
    reviewStatus: "rejected",
  },
];

/**
 * Illustrative Public Video Discovery results for the "other creator" sample
 * project. Invented for UI development; not from a real video.
 */
const DISCOVERY_PROJECT = "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e503";
function discovery(
  id: string,
  peak: number,
  authors: number,
  mentions: number,
  score: number,
  category: HighlightCandidate["category"],
  chapter: string | null,
  evidence: string[],
): HighlightCandidate {
  return {
    id: `c2000000-0000-4000-8000-0000000000${id}`,
    projectId: DISCOVERY_PROJECT,
    startSeconds: peak - 10,
    endSeconds: peak + 20,
    category,
    title: `${authors} viewers point at ${formatTimestamp(peak)}`,
    confidence: 0,
    evidence,
    signals: {},
    reviewStatus: "pending",
    detector: "comment_timestamps",
    finalScore: score,
    discovery: {
      peakSeconds: peak,
      mentions,
      distinctAuthors: authors,
      engagement: mentions * 6,
      chapter,
      breakdown: {
        mentions: score,
        engagement: Math.max(0, score - 0.15),
        independence: Math.min(1, score + 0.05),
        chapters: chapter ? 1 : null,
        keywords: 0.7,
      },
      categorySource: "comments (unverified)",
    },
  };
}

export const MOCK_DISCOVERY: HighlightCandidate[] = [
  discovery("d1", 765, 31, 42, 0.86, "car_crash", null, ["that crash at 12:45 😂", "12:45 I wasn't ready for that"]),
  discovery("d2", 2060, 24, 31, 0.79, "police_chase", "Police chase", ["34:20 best chase of the stream", "cops never stood a chance 34:20"]),
  discovery("d3", 4350, 17, 24, 0.66, "funny_npc", null, ["1:12:30 the NPC reaction lol"]),
];

export const MOCK_CLIPS: Clip[] = [
  {
    id: "d3000000-0000-4000-8000-000000000001",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501",
    candidateId: "c2000000-0000-4000-8000-000000000001",
    title: "Bridge escape (5 stars)",
    startSeconds: 3_910,
    endSeconds: 3_940,
    targetDuration: 30,
    status: "rendered",
    captionPresetKey: "bold-pop",
    createdAt: "2026-11-22T11:45:00Z",
  },
  {
    id: "d3000000-0000-4000-8000-000000000002",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501",
    candidateId: "c2000000-0000-4000-8000-000000000002",
    title: "Tanker chain reaction",
    startSeconds: 8_105,
    endSeconds: 8_120,
    targetDuration: 15,
    status: "draft",
    captionPresetKey: "neon-karaoke",
    createdAt: "2026-11-22T11:47:00Z",
  },
  {
    id: "d3000000-0000-4000-8000-000000000003",
    projectId: "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501",
    candidateId: "c2000000-0000-4000-8000-000000000003",
    title: "NPC vs parked car",
    startSeconds: 1_244,
    endSeconds: 1_289,
    targetDuration: 45,
    status: "failed",
    captionPresetKey: "clean-subtitle",
    createdAt: "2026-11-22T11:50:00Z",
  },
];

/** Mock sample caption used by the editor preview until transcription exists. */
export const MOCK_CAPTION_TEXT = "No way he just jumped the bridge with five stars";

export function getMockProject(id: string): Project | undefined {
  return MOCK_PROJECTS.find((p) => p.id === id);
}

export function getMockClip(id: string): Clip | undefined {
  return MOCK_CLIPS.find((c) => c.id === id);
}

/**
 * Sample retention curve for the own-channel mock project: a typical decay
 * with two rewatched moments (the bridge escape at ~65 min and the tanker
 * explosion at ~135 min). Deterministic: no randomness, no clock reads.
 */
export const MOCK_RETENTION: Record<string, RetentionAnalysis> = (() => {
  const durationSeconds = 14_520;
  const samples = Array.from({ length: 100 }, (_, i) => {
    const ratio = (i + 1) / 100;
    let watch = 0.32 + 0.68 * Math.exp(-i / 22) + 0.012 * Math.sin(i * 1.7);
    if (i >= 26 && i <= 27) watch += 0.38;
    if (i >= 55 && i <= 56) watch += 0.24;
    return {
      seconds: Math.round(ratio * durationSeconds),
      watchRatio: Math.round(watch * 1000) / 1000,
      relativePerformance: 0.62,
    };
  });
  return {
    "7d4f2a10-1c2b-4d3e-8f90-a1b2c3d4e501": {
      durationSeconds,
      samples,
      spikes: [
        // Peaks read from the curve above so the sample stays self-consistent.
        { startSeconds: 3775, endSeconds: 4066, peakSeconds: 3920, peakWatchRatio: samples[26]!.watchRatio, intensity: 1 },
        { startSeconds: 7986, endSeconds: 8276, peakSeconds: 8131, peakWatchRatio: samples[55]!.watchRatio, intensity: 0.86 },
      ],
      fetchedAt: "2026-11-22T11:20:00Z",
    },
  };
})();
