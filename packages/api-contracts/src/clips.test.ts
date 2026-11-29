import { describe, expect, it } from "vitest";
import {
  captionSegmentSchema,
  captionStyleSchema,
  createClipRequestSchema,
  registerSourceRequestSchema,
  saveCaptionTemplateRequestSchema,
  templateKey,
  updateClipRequestSchema,
} from "./clips";

const ID = "4f1c2b9e-8a5d-4c3e-9f1a-2b3c4d5e6f70";
const style = {
  fontFamily: "Inter",
  fontSize: 84,
  fontWeight: 900,
  textColor: "#FFFFFF",
  highlightColor: "#FACC15",
  outlineColor: "#000000",
  outlineWidth: 8,
  position: "middle",
  uppercase: true,
  animation: "pop",
  maxWordsPerLine: 3,
} as const;
const clip = {
  clipId: ID,
  title: "Bridge escape",
  startSeconds: 10,
  endSeconds: 40,
  targetDuration: 30,
  captionTemplateId: ID,
  captionStyle: style,
  crop: { mode: "fill", centerX: 0.5 },
  audio: {
    originalVolume: 1,
    normalize: true,
    music: null,
    voiceover: { enabled: false, voice: "en_US-joe-medium", speed: 1, volume: 1, duck: true },
  },
} as const;

describe("captionStyleSchema", () => {
  it("accepts a preset-shaped style", () => {
    expect(captionStyleSchema.safeParse(style).success).toBe(true);
  });

  it.each([
    { textColor: "white" },
    { textColor: "#FFF" },
    { fontSize: 8 },
    { fontSize: 500 },
    { outlineWidth: -1 },
    { position: "left" },
    { animation: "spin" },
    { maxWordsPerLine: 0 },
  ])("rejects %j", (patch) => {
    expect(captionStyleSchema.safeParse({ ...style, ...patch }).success).toBe(false);
  });
});

describe("updateClipRequestSchema", () => {
  it("accepts a valid clip", () => {
    expect(updateClipRequestSchema.safeParse(clip).success).toBe(true);
  });

  it("requires the end to be after the start", () => {
    const r = updateClipRequestSchema.safeParse({ ...clip, endSeconds: 10 });
    expect(r.success).toBe(false);
    expect(r.error?.issues[0]?.path).toEqual(["endSeconds"]);
  });

  it("limits a short to 60 seconds", () => {
    expect(updateClipRequestSchema.safeParse({ ...clip, endSeconds: 80 }).success).toBe(false);
    expect(updateClipRequestSchema.safeParse({ ...clip, endSeconds: 70.5 }).success).toBe(true); // 60.5 s: keyframe tolerance
  });

  it.each([20, 61, 0])("rejects target duration %s", (targetDuration) => {
    expect(updateClipRequestSchema.safeParse({ ...clip, targetDuration }).success).toBe(false);
  });

  it("rejects bad framing", () => {
    expect(updateClipRequestSchema.safeParse({ ...clip, crop: { mode: "stretch", centerX: 0.5 } }).success).toBe(false);
    expect(updateClipRequestSchema.safeParse({ ...clip, crop: { mode: "fill", centerX: 1.5 } }).success).toBe(false);
  });
});

describe("createClipRequestSchema", () => {
  it("needs a project and a source video", () => {
    expect(createClipRequestSchema.safeParse({ projectId: ID, sourceVideoId: ID, startSeconds: 5 }).success).toBe(true);
    expect(createClipRequestSchema.safeParse({ projectId: ID, startSeconds: 5 }).success).toBe(false);
  });
});

describe("captionSegmentSchema", () => {
  it("accepts a timed segment and rejects empty or backwards ones", () => {
    const ok = { start: 0, end: 2, text: "hello world", words: [{ word: "hello", start: 0, end: 1 }] };
    expect(captionSegmentSchema.safeParse(ok).success).toBe(true);
    expect(captionSegmentSchema.safeParse({ ...ok, text: "  " }).success).toBe(false);
    expect(captionSegmentSchema.safeParse({ ...ok, end: 0 }).success).toBe(false);
    expect(captionSegmentSchema.safeParse({ ...ok, text: "x".repeat(501) }).success).toBe(false);
  });
});

describe("registerSourceRequestSchema", () => {
  const base = {
    projectId: ID,
    storagePath: `${ID}/${ID}/${ID}.mp4`,
    originalFilename: "stream.mp4",
    mimeType: "video/mp4",
    sizeBytes: 1_000_000,
    rightsBasis: "own_content",
    rightsConfirmed: true,
  } as const;

  it("requires the rights attestation", () => {
    expect(registerSourceRequestSchema.safeParse(base).success).toBe(true);
    expect(registerSourceRequestSchema.safeParse({ ...base, rightsConfirmed: false }).success).toBe(false);
    const missing: Record<string, unknown> = { ...base };
    delete missing.rightsConfirmed;
    expect(registerSourceRequestSchema.safeParse(missing).success).toBe(false);
  });

  it("only accepts supported video types and rights bases", () => {
    expect(registerSourceRequestSchema.safeParse({ ...base, mimeType: "application/zip" }).success).toBe(false);
    expect(registerSourceRequestSchema.safeParse({ ...base, rightsBasis: "found_online" }).success).toBe(false);
  });
});

describe("caption voiceover flag", () => {
  it("defaults to not spoken and keeps an explicit choice", () => {
    const base = { start: 0, end: 2, text: "Best moments of GTA 6", words: [] };
    expect(captionSegmentSchema.parse(base).voiced).toBe(false);
    expect(captionSegmentSchema.parse({ ...base, voiced: true }).voiced).toBe(true);
  });
});

describe("caption templates", () => {
  it("validates a template request", () => {
    const ok = { organizationId: ID, name: "My hype style", style };
    expect(saveCaptionTemplateRequestSchema.safeParse(ok).success).toBe(true);
    expect(saveCaptionTemplateRequestSchema.safeParse({ ...ok, name: "  " }).success).toBe(false);
    expect(saveCaptionTemplateRequestSchema.safeParse({ ...ok, style: { ...style, fontSize: 900 } }).success).toBe(false);
  });

  it("makes keys the database accepts", () => {
    expect(templateKey("My Hype Style!", "a1B2c3")).toBe("my-hype-style-a1b2c3");
    expect(templateKey("???", "x9")).toBe("template-x9");
    expect(templateKey("a".repeat(100), "abcd").length).toBeLessThanOrEqual(60);
    expect(templateKey("Neon Karaoke 2", "zz")).toMatch(/^[a-z0-9-]{1,60}$/);
  });
});
