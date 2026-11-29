import { SIGNAL_LABELS, type HighlightScoreResult } from "@cliprush/shared-types";
import { formatScore } from "@/lib/format";

/** Per-signal bars. Unavailable signals are shown as such, never as an empty (zero) bar. */
export function ScoreBreakdown({ result }: { result: HighlightScoreResult }) {
  return (
    <ul className="space-y-2">
      {result.signals.map((s) => (
        <li key={s.signal} className="grid grid-cols-[9rem_1fr_2.5rem] items-center gap-3 text-xs">
          <span className="truncate text-muted-foreground">{SIGNAL_LABELS[s.signal]}</span>
          {s.score === null ? (
            <span className="rounded border border-dashed border-border px-2 py-0.5 text-center text-[11px] text-muted-foreground">
              unavailable · excluded
            </span>
          ) : (
            <div
              className="h-1.5 overflow-hidden rounded-full bg-muted"
              role="meter"
              aria-label={SIGNAL_LABELS[s.signal]}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(s.score * 100)}
            >
              <div className="h-full rounded-full bg-primary" style={{ width: `${s.score * 100}%` }} />
            </div>
          )}
          <span className="text-right tabular-nums">{formatScore(s.score)}</span>
        </li>
      ))}
    </ul>
  );
}
