import type { ClipDuration } from "@cliprush/shared-types";

export type Range = readonly [start: number, end: number];

export const MIN_CLIP_SECONDS = 3;

/** Editable window around a clip: some context either side, never below 0 or past the source end. */
export function editingWindow(clip: Range, sourceDuration: number | null, padding = 30): Range {
  const start = Math.max(0, clip[0] - padding);
  const rawEnd = clip[1] + padding;
  const end = sourceDuration !== null ? Math.min(sourceDuration, rawEnd) : rawEnd;
  return [start, Math.max(end, start + MIN_CLIP_SECONDS)];
}

/**
 * Applies a trim-handle move while keeping the clip within [MIN_CLIP_SECONDS, maxLength]
 * and inside the window. When a handle would make the clip too long, the
 * other handle follows it, so dragging feels natural instead of getting stuck.
 */
export function clampTrim(prev: Range, next: Range, window: Range, maxLength: number): Range {
  let [start, end] = next;
  start = Math.max(window[0], Math.min(start, window[1]));
  end = Math.max(window[0], Math.min(end, window[1]));

  const movedStart = start !== prev[0];
  const length = end - start;

  if (length > maxLength) {
    if (movedStart) end = start + maxLength;
    else start = end - maxLength;
  } else if (length < MIN_CLIP_SECONDS) {
    if (movedStart) start = end - MIN_CLIP_SECONDS;
    else end = start + MIN_CLIP_SECONDS;
  }

  // Shift back inside the window if the follow-along pushed past an edge.
  if (start < window[0]) {
    end += window[0] - start;
    start = window[0];
  }
  if (end > window[1]) {
    start -= end - window[1];
    end = window[1];
  }
  return [round(start), round(end)];
}

/** Sets the clip to exactly `duration` seconds, keeping the start where possible. */
export function applyDurationPreset(current: Range, duration: ClipDuration, window: Range): Range {
  let start = current[0];
  let end = start + duration;
  if (end > window[1]) {
    end = window[1];
    start = Math.max(window[0], end - duration);
  }
  return [round(start), round(end)];
}

function round(value: number): number {
  return Math.round(value * 10) / 10;
}
