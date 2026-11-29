import { describe, expect, it } from "vitest";
import type { Project } from "@cliprush/shared-types";
import { getPipelineSteps } from "./pipeline-steps";

const base: Project = {
  id: "p",
  organizationId: "o",
  title: "t",
  status: "awaiting_source",
  youtubeVideoId: "dQw4w9WgXcQ",
  youtube: null,
  hasAuthorizedSource: false,
  isOwnChannel: false,
  highlightCount: 0,
  clipCount: 0,
  createdAt: "2026-11-28T00:00:00Z",
  updatedAt: "2026-11-28T00:00:00Z",
};

const stateOf = (project: Project, key: string) => getPipelineSteps(project).find((s) => s.key === key)?.state;

describe("getPipelineSteps", () => {
  it("blocks analysis until an authorised source exists", () => {
    expect(stateOf(base, "analysis")).toBe("blocked");
    expect(stateOf({ ...base, hasAuthorizedSource: true }, "analysis")).toBe("current");
  });

  it("marks replay intelligence as limited for other creators' videos", () => {
    expect(stateOf(base, "replay")).toBe("limited");
    expect(stateOf({ ...base, isOwnChannel: true }, "replay")).toBe("upcoming");
  });

  it("shows a failed run as blocked", () => {
    expect(stateOf({ ...base, hasAuthorizedSource: true, status: "failed" }, "analysis")).toBe("blocked");
  });

  it("completes steps as data arrives", () => {
    const done = getPipelineSteps({
      ...base,
      youtube: {
        videoId: "dQw4w9WgXcQ",
        title: "x",
        channelTitle: "c",
        durationSeconds: 10,
        publishedAt: "2026-11-28T00:00:00Z",
        thumbnailUrl: null,
      },
      hasAuthorizedSource: true,
      isOwnChannel: true,
      highlightCount: 3,
      clipCount: 1,
    });
    expect(done.every((s) => s.state === "done")).toBe(true);
  });
});
