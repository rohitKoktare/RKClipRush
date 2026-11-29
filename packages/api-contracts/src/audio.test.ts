import { describe, expect, it } from "vitest";
import {
  audioSettingsSchema,
  DEFAULT_AUDIO,
  readAudioSettings,
  registerAudioTrackRequestSchema,
  VOICES,
} from "./audio";

const TRACK = "4f1c2b9e-8a5d-4c3e-9f1a-2b3c4d5e6f70";

describe("audioSettingsSchema", () => {
  it("accepts the defaults", () => {
    expect(audioSettingsSchema.safeParse(DEFAULT_AUDIO).success).toBe(true);
  });

  it("accepts music and a voiceover", () => {
    const value = {
      originalVolume: 0.3,
      normalize: false,
      music: { trackId: TRACK, startAt: 42.5, volume: 0.4, fadeOut: true },
      voiceover: { enabled: true, voice: "en_GB-cori-medium", speed: 1.1, volume: 1, duck: true },
    };
    expect(audioSettingsSchema.parse(value)).toEqual(value);
  });

  it.each([
    ["volume above 200%", { ...DEFAULT_AUDIO, originalVolume: 3 }],
    ["negative volume", { ...DEFAULT_AUDIO, originalVolume: -0.1 }],
    ["unknown voice", { ...DEFAULT_AUDIO, voiceover: { ...DEFAULT_AUDIO.voiceover, voice: "en_US-lessac-medium" } }],
    ["too fast", { ...DEFAULT_AUDIO, voiceover: { ...DEFAULT_AUDIO.voiceover, speed: 2 } }],
    ["music without a track id", { ...DEFAULT_AUDIO, music: { trackId: "x", startAt: 0, volume: 1, fadeOut: false } }],
  ])("rejects %s", (_label, value) => {
    expect(audioSettingsSchema.safeParse(value).success).toBe(false);
  });

  it("only lists voices licensed for commercial use", () => {
    for (const v of VOICES) expect(v.licence).not.toMatch(/NC/);
  });
});

describe("readAudioSettings", () => {
  it("fills in defaults for an empty or missing value", () => {
    expect(readAudioSettings({})).toEqual(DEFAULT_AUDIO);
    expect(readAudioSettings(null)).toEqual(DEFAULT_AUDIO);
  });

  it("keeps valid parts and drops invalid ones", () => {
    const read = readAudioSettings({ originalVolume: 0.5, music: { trackId: "nope" }, voiceover: { enabled: true } });
    expect(read.originalVolume).toBe(0.5);
    expect(read.music).toBeNull();
    expect(read.voiceover).toEqual({ ...DEFAULT_AUDIO.voiceover, enabled: true });
  });
});

describe("registerAudioTrackRequestSchema", () => {
  const ok = {
    projectId: TRACK,
    title: "Synthwave loop",
    storagePath: "org/audio/x.mp3",
    mimeType: "audio/mpeg",
    sizeBytes: 3_000_000,
    durationSeconds: 182.4,
    rightsBasis: "licensed",
    rightsConfirmed: true,
  } as const;

  it("accepts an attested upload", () => {
    expect(registerAudioTrackRequestSchema.safeParse(ok).success).toBe(true);
  });

  it("requires the rights confirmation", () => {
    expect(registerAudioTrackRequestSchema.safeParse({ ...ok, rightsConfirmed: false }).success).toBe(false);
  });

  it("rejects video files and huge files", () => {
    expect(registerAudioTrackRequestSchema.safeParse({ ...ok, mimeType: "video/mp4" }).success).toBe(false);
    expect(registerAudioTrackRequestSchema.safeParse({ ...ok, sizeBytes: 200 * 1024 * 1024 }).success).toBe(false);
  });
});
