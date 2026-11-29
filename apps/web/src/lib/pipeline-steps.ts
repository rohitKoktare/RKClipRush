import type { Project } from "@cliprush/shared-types";

export type StepState = "done" | "current" | "upcoming" | "blocked" | "limited";

export interface PipelineStep {
  key: string;
  title: string;
  detail: string;
  state: StepState;
}

/**
 * Derives the user-facing pipeline checklist from a project's state.
 * Pure function so the rules are unit-tested and shared by every screen.
 */
export function getPipelineSteps(project: Project): PipelineStep[] {
  const hasLink = project.youtubeVideoId !== null;
  const hasMetadata = project.youtube !== null;
  const hasSource = project.hasAuthorizedSource;
  const hasHighlights = project.highlightCount > 0;
  const hasClips = project.clipCount > 0;
  const failed = project.status === "failed";

  const steps: PipelineStep[] = [
    {
      key: "link",
      title: "Link YouTube video",
      detail: hasLink ? `Video ID ${project.youtubeVideoId}` : "Add a YouTube link to fetch metadata.",
      state: hasLink ? "done" : "current",
    },
    {
      key: "metadata",
      title: "Fetch metadata",
      detail: hasMetadata ? "Title, channel and duration from the YouTube Data API." : "Queued once the YouTube Data API is configured.",
      state: hasMetadata ? "done" : hasLink ? "current" : "upcoming",
    },
    {
      key: "source",
      title: "Upload authorised source",
      detail: hasSource
        ? "Rights attested at upload."
        : "Upload your own recording or a licensed file. Required for AI analysis.",
      state: hasSource ? "done" : hasLink ? "current" : "upcoming",
    },
    {
      key: "replay",
      title: "Replay intelligence",
      detail: project.isOwnChannel
        ? "Audience retention from the YouTube Analytics API for your channel."
        : "Not your channel: retention and replay signals are unavailable and are excluded from scoring.",
      state: project.isOwnChannel ? (hasHighlights ? "done" : "upcoming") : "limited",
    },
    {
      key: "analysis",
      title: "AI analysis & scoring",
      detail: failed
        ? "The last processing run failed. See the job list for details."
        : hasSource
          ? "Frames, audio and transcript are analysed, then candidates are scored."
          : "Waiting for an authorised source file.",
      state: failed ? "blocked" : hasHighlights ? "done" : hasSource ? "current" : "blocked",
    },
    {
      key: "clips",
      title: "Review, clip & export",
      detail: hasClips ? `${project.clipCount} clip(s) created.` : "Approve highlights, then render 1080×1920 clips.",
      state: hasClips ? "done" : hasHighlights ? "current" : "upcoming",
    },
  ];

  return steps;
}
