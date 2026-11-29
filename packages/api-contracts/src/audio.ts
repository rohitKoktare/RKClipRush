import { z } from "zod";
import { RIGHTS_BASES } from "@cliprush/shared-types";

/**
 * Audio for shorts: background music and a spoken voiceover of the captions.
 * Mirrored on the worker by AudioSettings in apps/worker/app/media/audio.py
 * (camelCase on the wire, stored in clips.audio).
 */

/**
 * Voiceover voices (Piper, open source, runs on the worker's CPU). Only voices whose
 * training data allows commercial use are listed; most other Piper voices, including
 * the Hindi ones, are non-commercial (CC BY-NC-SA) and are deliberately left out.
 */
export const VOICES = [
  { id: "en_US-joe-medium", label: "Joe", accent: "US English", gender: "male", licence: "CC0" },
  { id: "en_US-john-medium", label: "John", accent: "US English", gender: "male", licence: "Public domain" },
  { id: "en_US-kristin-medium", label: "Kristin", accent: "US English", gender: "female", licence: "Public domain" },
  { id: "en_GB-cori-medium", label: "Cori", accent: "UK English", gender: "female", licence: "CC BY 4.0" },
] as const;
export type VoiceId = (typeof VOICES)[number]["id"];
const VOICE_IDS = VOICES.map((v) => v.id) as [VoiceId, ...VoiceId[]];

const volume = z.number().min(0).max(2);

export const musicSettingsSchema = z.object({
  trackId: z.uuid(),
  /** Where in the song the short's music starts, in seconds. */
  startAt: z.number().min(0).max(3600),
  volume,
  /** Fade the music out over the last 1.5 s of the short. */
  fadeOut: z.boolean(),
});
export type MusicSettings = z.infer<typeof musicSettingsSchema>;

export const voiceoverSettingsSchema = z.object({
  enabled: z.boolean(),
  voice: z.enum(VOICE_IDS),
  /** 1 = the voice's natural pace; higher is faster. */
  speed: z.number().min(0.7).max(1.5),
  volume,
  /** Lower the game audio and music while the voice speaks. */
  duck: z.boolean(),
});
export type VoiceoverSettings = z.infer<typeof voiceoverSettingsSchema>;

export const audioSettingsSchema = z.object({
  /** Game/stream audio from the source video. 0 mutes it, 1 is unchanged. */
  originalVolume: volume,
  /** Even out loudness to YouTube's playback level (-14 LUFS). */
  normalize: z.boolean(),
  music: musicSettingsSchema.nullable(),
  voiceover: voiceoverSettingsSchema,
});
export type AudioSettings = z.infer<typeof audioSettingsSchema>;

export const DEFAULT_VOICEOVER: VoiceoverSettings = {
  enabled: false,
  voice: "en_US-joe-medium",
  speed: 1,
  volume: 1,
  duck: true,
};

export const DEFAULT_AUDIO: AudioSettings = { originalVolume: 1, normalize: true, music: null, voiceover: DEFAULT_VOICEOVER };

/** Reads stored clips.audio leniently: anything missing or invalid falls back to the default. */
export function readAudioSettings(raw: unknown): AudioSettings {
  const r = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const original = volume.safeParse(r.originalVolume);
  const music = musicSettingsSchema.safeParse(r.music);
  const voiceover = voiceoverSettingsSchema.safeParse({ ...DEFAULT_VOICEOVER, ...(r.voiceover as object | undefined) });
  return {
    originalVolume: original.success ? original.data : DEFAULT_AUDIO.originalVolume,
    normalize: typeof r.normalize === "boolean" ? r.normalize : DEFAULT_AUDIO.normalize,
    music: music.success ? music.data : null,
    voiceover: voiceover.success ? voiceover.data : DEFAULT_VOICEOVER,
  };
}

export const AUDIO_MIME_TYPES = ["audio/mpeg", "audio/wav", "audio/mp4", "audio/aac", "audio/ogg"] as const;
export const MAX_AUDIO_BYTES = 100 * 1024 * 1024;

/** Registers a music file the browser uploaded. The user attests they may use it. */
export const registerAudioTrackRequestSchema = z.object({
  projectId: z.uuid(),
  title: z.string().trim().min(1).max(120),
  storagePath: z.string().min(1).max(500),
  mimeType: z.enum(AUDIO_MIME_TYPES),
  sizeBytes: z.int().min(1).max(MAX_AUDIO_BYTES),
  /** Read by the browser from the file; the worker checks it again. */
  durationSeconds: z.number().positive().max(3600),
  rightsBasis: z.enum(RIGHTS_BASES),
  rightsConfirmed: z.literal(true, { error: "Confirm that you have the rights to this music" }),
});
export type RegisterAudioTrackRequest = z.infer<typeof registerAudioTrackRequestSchema>;
