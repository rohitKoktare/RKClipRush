/** Formats seconds as m:ss or h:mm:ss. */
export function formatTimestamp(totalSeconds: number): string {
  if (!Number.isFinite(totalSeconds) || totalSeconds < 0) return "--:--";
  const s = Math.floor(totalSeconds);
  const hours = Math.floor(s / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  const seconds = s % 60;
  const mm = hours > 0 ? String(minutes).padStart(2, "0") : String(minutes);
  const ss = String(seconds).padStart(2, "0");
  return hours > 0 ? `${hours}:${mm}:${ss}` : `${mm}:${ss}`;
}

/** Formats a [0, 1] score as a 0-100 integer string, or an em dash when null. */
export function formatScore(score: number | null): string {
  return score === null ? "—" : String(Math.round(score * 100));
}

// A fixed locale and time zone keep server and client output identical
// (avoids hydration mismatches) and avoid reading the clock during render.
const dateFormatter = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "—" : `${dateFormatter.format(date)} UTC`;
}

export function formatCount(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}
