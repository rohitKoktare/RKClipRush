"""Find moments worth clipping from the video file itself: loud audio and fast motion.

Two stages, so the cost stays roughly constant however long the stream is:

1. Audio (cheap, whole video). Loudness every 0.5 s, compared with the minute around it, so a
   sudden shout, explosion or crash stands out even in a loud game. Peaks become candidates.
2. Motion (decoding video is expensive, so only around the candidates plus a few evenly spaced
   reference samples). Motion is the average change between low-resolution frames.

Each candidate gets two signal scores in [0, 1], each a percentile within this video, so 0.95
means "louder (or faster) than 95% of this video". They feed the shared scoring engine; the other
signals (replay, retention, dialogue) stay unavailable and are not counted as zero.

Everything here is pure (numpy in, numbers out) and unit-tested; I/O lives in signals_io.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

HOP_SECONDS = 0.5
BASELINE_SECONDS = 60.0  # loudness is judged against the minute around it
SILENCE_DB = -50.0  # quieter than this is never a highlight
MIN_GAP_SECONDS = 40.0  # candidates closer than this are the same moment
LEAD_SECONDS = 10.0  # a short starts this long before the peak (the build-up)


def _np() -> Any:
    import numpy as np

    return np


def levels_db(samples: Any, rate: int, hop: float = HOP_SECONDS) -> Any:
    """RMS level in dBFS of each `hop`-second block of mono int16 or float samples."""
    np = _np()
    x = np.asarray(samples, dtype=np.float32)
    if x.dtype.kind == "f" and x.size and np.abs(x).max() > 1.5:  # int16 range given as float
        x = x / 32768.0
    size = max(1, round(rate * hop))
    blocks = len(x) // size
    if blocks == 0:
        return np.zeros(0, dtype=np.float32)
    rms = np.sqrt(np.mean(x[: blocks * size].reshape(blocks, size) ** 2, axis=1))
    return (20 * np.log10(np.maximum(rms, 1e-5))).astype(np.float32)


def rolling_median(x: Any, window: int) -> Any:
    """Centred rolling median (edges use the available part of the window)."""
    np = _np()
    x = np.asarray(x, dtype=np.float32)
    if len(x) == 0:
        return x
    half = max(1, window // 2)
    padded = np.pad(x, half, mode="edge")
    view = np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1)
    return np.median(view, axis=1)[: len(x)].astype(np.float32)


def smooth(x: Any, window: int) -> Any:
    """Centred moving average."""
    np = _np()
    x = np.asarray(x, dtype=np.float32)
    if window <= 1 or len(x) == 0:
        return x
    kernel = np.ones(window, dtype=np.float32) / window
    return np.convolve(np.pad(x, window // 2, mode="edge"), kernel, mode="valid")[: len(x)]


def percentile_rank(value: float, population: Any) -> float:
    """Share of `population` at or below `value`, in [0, 1]."""
    np = _np()
    pop = np.asarray(population, dtype=np.float32)
    if pop.size == 0:
        return 0.5
    return float(np.count_nonzero(pop <= value) / pop.size)


@dataclass(frozen=True, slots=True)
class AudioPeak:
    seconds: float
    excitement: float  # dB above the local baseline (plus sudden rises)
    level_db: float
    score: float  # percentile of `excitement` within this video


def audio_excitement(levels: Any, hop: float = HOP_SECONDS) -> Any:
    """How much louder each block is than the minute around it, plus credit for sudden rises."""
    np = _np()
    lv = smooth(levels, max(1, round(1.0 / hop)))
    baseline = rolling_median(lv, round(BASELINE_SECONDS / hop))
    excess = lv - baseline
    lag = max(1, round(1.5 / hop))
    rise = np.maximum(0.0, lv - np.concatenate([np.full(lag, lv[0] if len(lv) else 0.0), lv[:-lag]]))
    return smooth(excess + 0.5 * rise, max(1, round(2.0 / hop)))


def audio_peaks(levels: Any, max_peaks: int, hop: float = HOP_SECONDS) -> list[AudioPeak]:
    """The most exciting moments by sound, at least MIN_GAP_SECONDS apart, best first."""
    np = _np()
    if len(levels) < 3:
        return []
    excitement = audio_excitement(levels, hop)
    order = np.argsort(-excitement)
    gap = round(MIN_GAP_SECONDS / hop)
    chosen: list[int] = []
    for idx in order:
        i = int(idx)
        if levels[i] < SILENCE_DB:
            continue
        if any(abs(i - c) < gap for c in chosen):
            continue
        chosen.append(i)
        if len(chosen) >= max_peaks:
            break
    return [
        AudioPeak(
            seconds=round(i * hop + hop / 2, 2),
            excitement=float(excitement[i]),
            level_db=float(levels[i]),
            score=percentile_rank(float(excitement[i]), excitement),
        )
        for i in chosen
    ]


def frame_motion(frames: Any) -> Any:
    """Mean absolute change between consecutive grayscale frames (0 to 255), one per frame pair."""
    np = _np()
    f = np.asarray(frames, dtype=np.float32)
    if len(f) < 2:
        return np.zeros(0, dtype=np.float32)
    return np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))


def window_motion(motion: Any) -> float:
    """One number for a stretch of video: sustained movement, not single jumps.

    The 75th percentile of frame-to-frame changes. A hard cut (a new clip in a compilation, a menu
    opening) is one huge change and barely moves it; continuous action raises it.
    """
    np = _np()
    m = np.asarray(motion, dtype=np.float32)
    if m.size == 0:
        return 0.0
    return float(np.percentile(m, 75))


def clip_window(
    peak: float, duration: float, length: float = 30.0, lead: float = LEAD_SECONDS
) -> tuple[float, float]:
    """A `length`-second short around a peak, starting `lead` seconds before it, inside the video."""
    length = min(length, duration)
    start = min(max(0.0, peak - lead), max(0.0, duration - length))
    return round(start, 2), round(start + length, 2)


def describe(audio: float | None, visual: float | None) -> str:
    """Short, honest title: what the signals say, not a guess at what happens."""
    loud = audio is not None and audio >= 0.9
    fast = visual is not None and visual >= 0.8
    if loud and fast:
        return "Loud, fast action"
    if loud:
        return "Sudden loud moment"
    if fast:
        return "Fast on-screen action"
    return "Lively moment"
