import { SIGNAL_LABELS, SIGNAL_TYPES, DEFAULT_SIGNAL_WEIGHTS, type VideoSignal } from "@cliprush/shared-types";
import { StatusBadge } from "@/components/status-badge";

/**
 * Shows which scoring inputs exist for a project. Missing signals are listed
 * with the reason, and are excluded from scoring rather than counted as zero.
 */
export function SignalAvailability({ signals }: { signals: VideoSignal[] }) {
  return (
    <ul className="divide-y divide-border">
      {SIGNAL_TYPES.map((type) => {
        const signal = signals.find((s) => s.signal === type);
        const availability = signal?.availability ?? "unavailable";
        return (
          <li key={type} className="flex items-start justify-between gap-4 py-3 first:pt-0 last:pb-0">
            <div className="min-w-0">
              <p className="text-sm font-medium">
                {SIGNAL_LABELS[type]}{" "}
                <span className="text-xs font-normal text-muted-foreground">
                  · weight {Math.round(DEFAULT_SIGNAL_WEIGHTS[type] * 100)}%
                </span>
              </p>
              <p className="text-xs text-muted-foreground">
                {signal ? (signal.reason ?? `via ${signal.provider}`) : "Not computed yet."}
              </p>
            </div>
            <StatusBadge
              label={availability === "available" ? "Available" : availability === "error" ? "Error" : "Unavailable"}
              tone={availability === "available" ? "success" : availability === "error" ? "danger" : "neutral"}
            />
          </li>
        );
      })}
    </ul>
  );
}
