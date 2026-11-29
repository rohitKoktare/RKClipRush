import type { CaptionSegment, CaptionWord } from "@cliprush/shared-types";

const round3 = (n: number) => Math.round(n * 1000) / 1000;

/** Spreads the words of `text` evenly across [start, end]. Used when a caption's text is edited. */
export function evenWords(text: string, start: number, end: number): CaptionWord[] {
  const tokens = text.split(/\s+/).filter(Boolean);
  if (tokens.length === 0 || end <= start) return [];
  const step = (end - start) / tokens.length;
  return tokens.map((word, i) => ({
    word: word.slice(0, 60),
    start: round3(start + i * step),
    end: round3(start + (i + 1) * step),
  }));
}

/**
 * Re-times captions after the clip's start moves by `delta` seconds (positive = later).
 * Caption times are relative to the clip start, so everything shifts by -delta; segments
 * that fall entirely outside [0, duration] are dropped and the rest are clamped.
 */
export function shiftSegments(segments: CaptionSegment[], delta: number, duration: number): CaptionSegment[] {
  const out: CaptionSegment[] = [];
  for (const seg of segments) {
    const start = seg.start - delta;
    const end = seg.end - delta;
    if (end <= 0 || start >= duration) continue;
    const words = seg.words
      .map((w) => ({ ...w, start: round3(w.start - delta), end: round3(w.end - delta) }))
      .filter((w) => w.end > 0 && w.start < duration)
      .map((w) => ({ ...w, start: Math.max(0, w.start), end: Math.min(duration, w.end) }));
    out.push({ ...seg, start: round3(Math.max(0, start)), end: round3(Math.min(duration, end)), words });
  }
  return out;
}

/** Applies an edited text to a segment, re-timing its words evenly. */
export function withText(segment: CaptionSegment, text: string): CaptionSegment {
  return { ...segment, text, words: evenWords(text, segment.start, segment.end) };
}

export interface ActiveCaption {
  /** Words of the line currently on screen. */
  words: string[];
  /** Index of the word being spoken within `words`, or -1 between words. */
  current: number;
}

/**
 * What the preview should show at time `t` (seconds from the clip start): the line of at most
 * `perLine` words that contains the spoken word, mirroring how the renderer chunks lines.
 */
export function captionAt(segments: CaptionSegment[], t: number, perLine: number): ActiveCaption | null {
  const seg = segments.find((s) => t >= s.start && t < s.end);
  if (!seg) return null;
  const words = seg.words.length > 0 ? seg.words : evenWords(seg.text, seg.start, seg.end);
  if (words.length === 0) return null;
  let spoken = words.findIndex((w) => t >= w.start && t < w.end);
  if (spoken === -1) {
    // Between words: keep the previous word's line on screen.
    spoken = Math.max(0, words.findLastIndex((w) => w.end <= t));
  }
  const first = Math.floor(spoken / perLine) * perLine;
  const line = words.slice(first, first + perLine);
  const current = words.findIndex((w) => t >= w.start && t < w.end);
  return { words: line.map((w) => w.word), current: current === -1 ? -1 : current - first };
}
