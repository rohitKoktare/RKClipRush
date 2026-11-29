"""highlight_detect: find moments worth clipping in an uploaded video, from its sound and motion.

payload {projectId, sourceVideoId}

Writes ranked highlight_candidates (detector "media_signals") with one highlight_scores row per
signal: audio and visual excitement are measured; replay, retention and dialogue are stored as
unavailable (never zero), and the scoring engine re-normalises the weights over what is measured.
Idempotent: each run replaces this project's media_signals candidates.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.domain.enums import SignalType
from app.highlights.detect import (
    AudioPeak,
    audio_peaks,
    clip_window,
    describe,
    percentile_rank,
    window_motion,
)
from app.highlights.signals_io import read_audio_levels, read_motion
from app.jobs.context import JobContext
from app.jobs.errors import JobError, PermanentJobError
from app.jobs.media_jobs import _payload_id, _ready_source, _source_input
from app.scoring.engine import DEFAULT_WEIGHTS, SCORING_VERSION, compute_highlight_score

DETECTOR = "media_signals"
PROVIDER = "media-signals-v1"
MAX_CANDIDATES = 16  # analysed for motion
MAX_RESULTS = 10  # kept
REFERENCE_SAMPLES = 12  # evenly spaced motion samples: what "normal" motion looks like here
MOTION_SPAN = 12.0  # seconds of video read around each peak
REFERENCE_SPAN = 6.0

UNMEASURED = {
    SignalType.REPLAY_INTENSITY: "Replay data comes from YouTube Analytics, not from the video file.",
    SignalType.AUDIENCE_RETENTION: "Retention comes from YouTube Analytics, not from the video file.",
    SignalType.DIALOGUE_CONTEXT: "Speech content is not analysed yet.",
}


def _clock(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def _motion_around(
    ctx: JobContext, ffmpeg: str, source: str, peaks: list[AudioPeak], duration: float
) -> tuple[dict[float, float], list[float], str | None]:
    """Motion near each peak and at evenly spaced reference points. Returns (by peak, reference, error)."""
    by_peak: dict[float, float] = {}
    reference: list[float] = []
    total = len(peaks) + REFERENCE_SAMPLES
    try:
        for i, peak in enumerate(peaks):
            ctx.progress(45 + int(45 * i / total), f"Measuring motion ({i + 1} of {len(peaks)} moments)")
            start = max(0.0, peak.seconds - MOTION_SPAN / 2)
            by_peak[peak.seconds] = window_motion(read_motion(ffmpeg, source, start, MOTION_SPAN))
        for j in range(REFERENCE_SAMPLES):
            ctx.progress(45 + int(45 * (len(peaks) + j) / total), "Measuring typical motion")
            at = duration * (j + 0.5) / REFERENCE_SAMPLES
            reference.append(
                window_motion(read_motion(ffmpeg, source, max(0.0, at - REFERENCE_SPAN / 2), REFERENCE_SPAN))
            )
    except JobError as exc:
        return {}, [], str(exc)[:300]
    return by_peak, reference, None


def highlight_detect(ctx: JobContext) -> dict[str, Any]:
    repo = ctx.deps.require_repo()
    ffmpeg, _ffprobe = ctx.deps.require_ffmpeg()
    source_id = _payload_id(ctx, "sourceVideoId")

    ctx.progress(3, "Loading video")
    source = _ready_source(ctx, {"source_video_id": source_id})
    if not source.get("audio_codec"):
        raise PermanentJobError(
            "This video has no sound, and moments are found from the sound first. "
            "Upload a recording with audio.",
            code="no_audio",
        )
    duration = float(source.get("duration_seconds") or 0)
    if duration < 20:
        raise PermanentJobError("The video is too short to look for highlights.", code="too_short")

    path = _source_input(ctx, source)
    ctx.progress(8, "Listening to the whole video")
    levels = read_audio_levels(
        ffmpeg, path, duration, lambda f: ctx.progress(8 + int(35 * f), "Listening to the whole video")
    )
    peaks = audio_peaks(levels, MAX_CANDIDATES)
    if not peaks:
        repo.replace_media_candidates(source["project_id"], [])
        return {"candidates": 0, "reason": "The video is silent or too quiet to find moments by sound."}

    by_peak, reference, motion_error = _motion_around(ctx, ffmpeg, path, peaks, duration)
    population = reference + list(by_peak.values())

    ctx.progress(92, "Scoring")
    scored_at = datetime.now(UTC).isoformat()
    weights = {s.value: w for s, w in DEFAULT_WEIGHTS.items()}
    items: list[tuple[float, dict[str, Any], list[dict[str, Any]]]] = []
    for peak in peaks:
        audio_score = round(peak.score, 4)
        visual_score = (
            round(percentile_rank(by_peak[peak.seconds], population), 4) if peak.seconds in by_peak else None
        )
        result = compute_highlight_score(
            {SignalType.AUDIO_EXCITEMENT: audio_score, SignalType.VISUAL_EXCITEMENT: visual_score}
        )
        start, end = clip_window(peak.seconds, duration)
        evidence = [f"{peak.excitement:.0f} dB louder than the minute around it"]
        if visual_score is not None:
            evidence.append(f"More motion than {round(visual_score * 100)}% of sampled moments")
        row = {
            "organization_id": source["organization_id"],
            "project_id": source["project_id"],
            "source_video_id": source_id,
            "job_id": ctx.job.id,
            "start_seconds": start,
            "end_seconds": end,
            "category": "other",
            "title": f"{describe(audio_score, visual_score)} at {_clock(peak.seconds)}",
            "confidence": None,  # a relative loudness/motion score is not a certainty
            "evidence": evidence,
            "detector": DETECTOR,
            "final_score": round(result.final_score, 4) if result.final_score is not None else None,
            "score_coverage": round(result.coverage, 4),
            "scoring_version": SCORING_VERSION,
            "scoring_weights": weights,
            "scored_at": scored_at,
        }
        scores = [
            {
                "organization_id": source["organization_id"],
                "signal_type": c.signal.value,
                "availability": "available" if c.score is not None else "unavailable",
                "score": c.score,
                "weight": c.weight,
                "effective_weight": round(c.effective_weight, 5),
            }
            for c in result.signals
        ]
        items.append((result.final_score or 0.0, row, scores))

    items.sort(key=lambda item: item[0], reverse=True)
    kept = items[:MAX_RESULTS]
    repo.replace_media_candidates(source["project_id"], [(row, scores) for _, row, scores in kept])

    signals = [
        {
            "organization_id": source["organization_id"],
            "project_id": source["project_id"],
            "source_video_id": source_id,
            "job_id": ctx.job.id,
            "signal_type": SignalType.AUDIO_EXCITEMENT.value,
            "availability": "available",
            "provider": PROVIDER,
            "reason": None,
            "summary": {"blocks": len(levels), "candidates": len(peaks)},
        },
        {
            "organization_id": source["organization_id"],
            "project_id": source["project_id"],
            "source_video_id": source_id,
            "job_id": ctx.job.id,
            "signal_type": SignalType.VISUAL_EXCITEMENT.value,
            "availability": "available" if motion_error is None else "error",
            "provider": PROVIDER,
            "reason": motion_error,
            "summary": {"samples": len(population)},
        },
    ]
    repo.upsert_video_signals(signals)
    return {
        "candidates": len(kept),
        "audioPeaks": len(peaks),
        "motionMeasured": motion_error is None,
        "durationSeconds": round(duration, 1),
        "unmeasured": [s.value for s in UNMEASURED],
    }
