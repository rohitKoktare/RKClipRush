import { z } from "zod";

/** YouTube video IDs are 11 characters from the URL-safe base64 alphabet. */
export const YOUTUBE_VIDEO_ID_PATTERN = /^[A-Za-z0-9_-]{11}$/;

const YOUTUBE_HOSTS = new Set([
  "youtube.com",
  "www.youtube.com",
  "m.youtube.com",
  "music.youtube.com",
  "youtube-nocookie.com",
  "www.youtube-nocookie.com",
]);
const SHORT_HOSTS = new Set(["youtu.be", "www.youtu.be"]);

/** Path prefixes whose next segment is the video ID, e.g. /shorts/<id>. */
const ID_PATH_PREFIXES = ["shorts", "live", "embed", "v", "e"];

/**
 * Extracts the video ID from a YouTube URL. Returns null for anything that is
 * not an unambiguous link to a single video (channels, playlists, search, etc.).
 *
 * This is pure string parsing. It does not contact YouTube and says nothing
 * about whether the video exists or whether we may download it (we may not).
 */
export function parseYouTubeVideoId(input: string): string | null {
  const raw = input.trim();
  if (raw.length === 0 || raw.length > 2048) return null;

  // A bare ID is accepted for convenience.
  if (YOUTUBE_VIDEO_ID_PATTERN.test(raw)) return raw;

  // Only add a scheme when none is present; "javascript:..." etc. must fail.
  const hasScheme = /^[a-z][a-z0-9+.-]*:/i.test(raw);
  let url: URL;
  try {
    url = new URL(hasScheme ? raw : `https://${raw}`);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") return null;

  const host = url.hostname.toLowerCase();
  const segments = url.pathname.split("/").filter(Boolean);
  let candidate: string | null | undefined = null;

  if (SHORT_HOSTS.has(host)) {
    candidate = segments[0];
  } else if (YOUTUBE_HOSTS.has(host)) {
    if (segments[0] === "watch") {
      candidate = url.searchParams.get("v");
    } else if (segments[0] && ID_PATH_PREFIXES.includes(segments[0])) {
      candidate = segments[1];
    }
  } else {
    return null;
  }

  return candidate && YOUTUBE_VIDEO_ID_PATTERN.test(candidate) ? candidate : null;
}

/** Zod schema: accepts a YouTube URL (or bare ID) and outputs the video ID. */
export const youtubeVideoUrlSchema = z
  .string()
  .trim()
  .min(1, "Paste a YouTube video link")
  .transform((value, ctx) => {
    const id = parseYouTubeVideoId(value);
    if (!id) {
      ctx.addIssue({
        code: "custom",
        message: "That is not a link to a single YouTube video",
      });
      return z.NEVER;
    }
    return id;
  });

export const youtubeVideoIdSchema = z
  .string()
  .regex(YOUTUBE_VIDEO_ID_PATTERN, "Invalid YouTube video ID");

/** Official privacy-enhanced embed URL. Embedding is permitted; downloading is not. */
export function youtubeEmbedUrl(videoId: string): string {
  if (!YOUTUBE_VIDEO_ID_PATTERN.test(videoId)) {
    throw new Error("Invalid YouTube video ID");
  }
  return `https://www.youtube-nocookie.com/embed/${videoId}`;
}

export function youtubeWatchUrl(videoId: string): string {
  if (!YOUTUBE_VIDEO_ID_PATTERN.test(videoId)) {
    throw new Error("Invalid YouTube video ID");
  }
  return `https://www.youtube.com/watch?v=${videoId}`;
}
