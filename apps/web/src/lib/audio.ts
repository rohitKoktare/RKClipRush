import { AUDIO_MIME_TYPES } from "@cliprush/api-contracts";

type AudioMime = (typeof AUDIO_MIME_TYPES)[number];

const EXTENSION_TYPES: Record<string, AudioMime> = {
  mp3: "audio/mpeg",
  wav: "audio/wav",
  m4a: "audio/mp4",
  aac: "audio/aac",
  ogg: "audio/ogg",
  oga: "audio/ogg",
};

/** Browsers report audio types inconsistently (audio/x-wav, audio/x-m4a…), so trust the extension first. */
export function detectAudioMime(name: string, type: string): AudioMime | null {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  if (EXTENSION_TYPES[ext]) return EXTENSION_TYPES[ext];
  return AUDIO_MIME_TYPES.find((t) => t === type) ?? null;
}

/** A readable title from a file name: "my_track-final.mp3" -> "my track final". */
export function titleFromFilename(name: string): string {
  const base = name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
  return (base || "Untitled track").slice(0, 120);
}

/**
 * Latest point the music can start so the whole short still has music, or the end of the
 * song minus a second when the song is shorter than the short.
 */
export function maxMusicStart(songSeconds: number, shortSeconds: number): number {
  return Math.max(0, Math.floor((songSeconds - Math.min(shortSeconds, songSeconds - 1)) * 10) / 10);
}

/** Where the music should be at `videoTime`, given the short starts at `clipStart` in the source. */
export function musicTimeFor(videoTime: number, clipStart: number, musicStart: number): number {
  return Math.max(0, musicStart + (videoTime - clipStart));
}
