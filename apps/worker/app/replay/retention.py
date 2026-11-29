"""Replay Intelligence: audience-retention analysis (Module B, prototype groundwork).

Data source: the YouTube Analytics API v2 `reports.query` endpoint, for videos
on the creator's own connected channel only, with the dimension
`elapsedVideoTimeRatio` and the metrics `audienceWatchRatio` and
`relativeRetentionPerformance`.

Nothing here talks to YouTube. These are pure functions over the report so
they can be tested now and fed with real data once OAuth (Module A) lands.

For other creators' videos there is no official source of replay/retention
timestamps; callers must mark the signal unavailable rather than guess.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

ELAPSED = "elapsedVideoTimeRatio"
WATCH_RATIO = "audienceWatchRatio"
RELATIVE = "relativeRetentionPerformance"


class RetentionReportError(ValueError):
    """The Analytics API response is missing required columns or contains invalid values."""


@dataclass(frozen=True, slots=True)
class RetentionPoint:
    elapsed_ratio: float
    audience_watch_ratio: float
    relative_retention_performance: float | None = None


@dataclass(frozen=True, slots=True)
class TimedRetentionPoint:
    elapsed_ratio: float
    start_seconds: float
    end_seconds: float
    audience_watch_ratio: float
    relative_retention_performance: float | None


@dataclass(frozen=True, slots=True)
class RetentionSpike:
    start_seconds: float
    end_seconds: float
    peak_seconds: float
    peak_watch_ratio: float
    peak_z: float
    # Heuristic mapping of the spike strength to [0, 1] for the scoring engine.
    intensity: float


def parse_retention_report(report: Mapping[str, Any]) -> list[RetentionPoint]:
    """Parses a reports.query response into points sorted by elapsed ratio."""
    headers = report.get("columnHeaders")
    if not isinstance(headers, list):
        raise RetentionReportError("columnHeaders missing")
    names = [h.get("name") for h in headers if isinstance(h, Mapping)]
    try:
        i_elapsed, i_watch = names.index(ELAPSED), names.index(WATCH_RATIO)
    except ValueError as exc:
        raise RetentionReportError(f"report must include {ELAPSED} and {WATCH_RATIO}") from exc
    i_relative = names.index(RELATIVE) if RELATIVE in names else None

    points: list[RetentionPoint] = []
    for row in report.get("rows") or []:
        try:
            elapsed = float(row[i_elapsed])
            watch = float(row[i_watch])
            relative = (
                float(row[i_relative]) if i_relative is not None and row[i_relative] is not None else None
            )
        except (TypeError, ValueError, IndexError) as exc:
            raise RetentionReportError(f"invalid row: {row!r}") from exc
        if not (0.0 <= elapsed <= 1.0) or not math.isfinite(watch) or watch < 0:
            raise RetentionReportError(f"out-of-range row: {row!r}")
        points.append(RetentionPoint(elapsed, watch, relative))

    points.sort(key=lambda p: p.elapsed_ratio)
    return points


def to_timestamps(points: Sequence[RetentionPoint], duration_seconds: float) -> list[TimedRetentionPoint]:
    """Converts elapsed-time ratios into time ranges.

    Each point describes the slice of the video ending at its ratio (the API
    reports 0.01, 0.02, ... 1.0), so a point spans from the previous point's
    position to its own.
    """
    if duration_seconds <= 0 or not math.isfinite(duration_seconds):
        raise ValueError("duration_seconds must be positive")
    timed: list[TimedRetentionPoint] = []
    previous_end = 0.0
    for p in points:
        end = p.elapsed_ratio * duration_seconds
        timed.append(
            TimedRetentionPoint(
                elapsed_ratio=p.elapsed_ratio,
                start_seconds=round(previous_end, 3),
                end_seconds=round(end, 3),
                audience_watch_ratio=p.audience_watch_ratio,
                relative_retention_performance=p.relative_retention_performance,
            )
        )
        previous_end = end
    return timed


def _rolling_median(values: Sequence[float], window: int) -> list[float]:
    half = window // 2
    return [statistics.median(values[max(0, i - half) : i + half + 1]) for i in range(len(values))]


def detect_retention_spikes(
    points: Sequence[TimedRetentionPoint],
    *,
    z_threshold: float = 2.0,
    baseline_window: int = 9,
    min_points: int = 12,
    min_scale: float = 0.02,
    skip_intro_ratio: float = 0.05,
) -> list[RetentionSpike]:
    """Finds segments watched unusually often relative to the surrounding trend.

    Retention normally decays over a video, so raw values are compared with a
    rolling-median baseline. Residuals are standardised with a robust z-score
    (median / MAD), and consecutive points above `z_threshold` are merged into
    one spike. Returns [] when there is too little data to judge.

    `min_scale` floors the noise estimate (in audienceWatchRatio units) so that
    on very smooth curves tiny wiggles are not reported as spikes; a spike must
    rise at least z_threshold * min_scale above the trend. The intro
    (first `skip_intro_ratio` of the video) is ignored because the steep early
    drop-off is normal and not a replay signal.

    These parameters are starting heuristics to be tuned on real channel data.
    """
    if len(points) < min_points:
        return []

    values = [p.audience_watch_ratio for p in points]
    baseline = _rolling_median(values, baseline_window)
    residuals = [v - b for v, b in zip(values, baseline, strict=True)]
    center = statistics.median(residuals)
    mad = statistics.median(abs(r - center) for r in residuals)
    # 1.4826 scales MAD to a standard deviation for normal data. A floor
    # avoids dividing by ~0 on perfectly flat curves.
    scale = max(1.4826 * mad, min_scale)
    z_scores = [
        (r - center) / scale if p.elapsed_ratio > skip_intro_ratio else -math.inf
        for r, p in zip(residuals, points, strict=True)
    ]

    spikes: list[RetentionSpike] = []
    run: list[int] = []
    for i, z in enumerate([*z_scores, -math.inf]):  # sentinel flushes the last run
        if z >= z_threshold:
            run.append(i)
            continue
        if run:
            peak = max(run, key=lambda j: z_scores[j])
            peak_z = z_scores[peak]
            spikes.append(
                RetentionSpike(
                    start_seconds=points[run[0]].start_seconds,
                    end_seconds=points[run[-1]].end_seconds,
                    peak_seconds=round((points[peak].start_seconds + points[peak].end_seconds) / 2, 3),
                    peak_watch_ratio=points[peak].audience_watch_ratio,
                    peak_z=round(peak_z, 3),
                    intensity=round(min(1.0, peak_z / (2 * z_threshold)), 4),
                )
            )
            run = []
    return spikes
