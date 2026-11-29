"use client";

import { useId, useState, type KeyboardEvent, type PointerEvent } from "react";
import type { ReplaySpike, RetentionSample } from "@cliprush/shared-types";
import { formatTimestamp } from "@/lib/format";

const W = 720;
const H = 240;
const PAD = { top: 16, right: 16, bottom: 28, left: 40 };
const PLOT_W = W - PAD.left - PAD.right;
const PLOT_H = H - PAD.top - PAD.bottom;

/** Clean y-axis ticks: steps of 0.25 up to a rounded maximum (watch ratio can exceed 1). */
function yTicks(max: number): number[] {
  const top = Math.max(1, Math.ceil(max * 4) / 4);
  return Array.from({ length: Math.round(top / 0.25) + 1 }, (_, i) => i * 0.25);
}

/**
 * Audience retention over video time. One series, so no legend: the card title
 * names it. Rewatched segments are shaded bands with a marker at the peak.
 * Hover or arrow keys move a crosshair that snaps to the nearest sample.
 */
export function RetentionChart({
  samples,
  spikes,
  durationSeconds,
}: {
  samples: RetentionSample[];
  spikes: ReplaySpike[];
  durationSeconds: number;
}) {
  const titleId = useId();
  const [active, setActive] = useState<number | null>(null);

  const ticks = yTicks(Math.max(...samples.map((s) => s.watchRatio)));
  const yMax = ticks[ticks.length - 1]!;
  const x = (seconds: number) => PAD.left + (seconds / durationSeconds) * PLOT_W;
  const y = (ratio: number) => PAD.top + PLOT_H - (ratio / yMax) * PLOT_H;

  const points = samples.map((s) => `${x(s.seconds).toFixed(1)},${y(s.watchRatio).toFixed(1)}`);
  const line = `M${points.join("L")}`;
  const area = `${line}L${x(samples[samples.length - 1]!.seconds).toFixed(1)},${y(0)}L${x(samples[0]!.seconds).toFixed(1)},${y(0)}Z`;
  const xTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * durationSeconds);

  const nearest = (seconds: number) => {
    let best = 0;
    for (let i = 1; i < samples.length; i++) {
      if (Math.abs(samples[i]!.seconds - seconds) < Math.abs(samples[best]!.seconds - seconds)) best = i;
    }
    return best;
  };

  const onPointerMove = (e: PointerEvent<SVGRectElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const fraction = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    setActive(nearest(fraction * durationSeconds));
  };

  const onKeyDown = (e: KeyboardEvent<SVGSVGElement>) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const step = e.key === "ArrowRight" ? 1 : -1;
    setActive((i) => Math.min(samples.length - 1, Math.max(0, (i ?? (step > 0 ? -1 : samples.length)) + step)));
  };

  const sample = active !== null ? samples[active]! : null;
  const inSpike = sample ? spikes.find((s) => sample.seconds >= s.startSeconds && sample.seconds <= s.endSeconds) : null;

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="h-auto w-full touch-none select-none rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
        role="img"
        aria-labelledby={titleId}
        tabIndex={0}
        onKeyDown={onKeyDown}
        onBlur={() => setActive(null)}
      >
        <title id={titleId}>
          {`Audience watch ratio across the video, with ${spikes.length} rewatched segment${spikes.length === 1 ? "" : "s"}. Use the left and right arrow keys to read values.`}
        </title>

        {/* Gridlines + y labels: recessive hairlines */}
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} className="stroke-border" strokeWidth={1} />
            <text x={PAD.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[11px] tabular-nums">
              {t.toFixed(2)}
            </text>
          </g>
        ))}
        {xTicks.map((t, i) => (
          <text
            key={t}
            x={x(t)}
            y={H - 8}
            textAnchor={i === 0 ? "start" : i === xTicks.length - 1 ? "end" : "middle"}
            className="fill-muted-foreground text-[11px] tabular-nums"
          >
            {formatTimestamp(t)}
          </text>
        ))}

        {/* Rewatched segments */}
        {spikes.map((s) => (
          <rect
            key={s.startSeconds}
            x={x(s.startSeconds)}
            y={PAD.top}
            width={Math.max(3, x(s.endSeconds) - x(s.startSeconds))}
            height={PLOT_H}
            className="fill-foreground/[0.07]"
          />
        ))}

        <path d={area} className="fill-primary/10" />
        <path d={line} className="fill-none stroke-primary" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />

        {/* Peak markers: >= 8px with a 2px surface ring */}
        {spikes.map((s) => (
          <circle
            key={s.peakSeconds}
            cx={x(s.peakSeconds)}
            cy={y(s.peakWatchRatio)}
            r={4}
            className="fill-primary stroke-card"
            strokeWidth={2}
          />
        ))}

        {sample ? (
          <g pointerEvents="none">
            <line x1={x(sample.seconds)} x2={x(sample.seconds)} y1={PAD.top} y2={PAD.top + PLOT_H} className="stroke-muted-foreground/60" strokeWidth={1} />
            <circle cx={x(sample.seconds)} cy={y(sample.watchRatio)} r={4} className="fill-primary stroke-card" strokeWidth={2} />
          </g>
        ) : null}

        {/* Hit area larger than the line: the whole plot */}
        <rect
          x={PAD.left}
          y={PAD.top}
          width={PLOT_W}
          height={PLOT_H}
          fill="transparent"
          onPointerMove={onPointerMove}
          onPointerLeave={() => setActive(null)}
        />
      </svg>

      {sample ? (
        <div
          role="status"
          className="pointer-events-none absolute top-2 z-10 min-w-40 rounded-md border border-border bg-popover px-3 py-2 text-xs shadow-lg"
          style={
            (x(sample.seconds) / W) > 0.6
              ? { right: `${(1 - x(sample.seconds) / W) * 100 + 2}%` }
              : { left: `${(x(sample.seconds) / W) * 100 + 2}%` }
          }
        >
          <p className="font-medium tabular-nums">{formatTimestamp(sample.seconds)}</p>
          <p className="mt-1 flex items-center gap-2 text-muted-foreground">
            <span aria-hidden className="h-0.5 w-3 rounded-full bg-primary" />
            Watch ratio <span className="ml-auto text-foreground tabular-nums">{sample.watchRatio.toFixed(2)}</span>
          </p>
          {sample.relativePerformance !== null ? (
            <p className="text-muted-foreground">
              vs similar videos{" "}
              <span className="ml-1 text-foreground tabular-nums">{Math.round(sample.relativePerformance * 100)}%</span>
            </p>
          ) : null}
          {inSpike ? <p className="mt-1 font-medium text-foreground">Rewatched segment</p> : null}
        </div>
      ) : null}
    </div>
  );
}
