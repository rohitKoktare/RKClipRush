"""Highlight detection from the video file: the maths, then the job on a real (synthetic) video."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from app.config import Settings
from app.domain.enums import JobStatus, JobType
from app.highlights.detect import (
    audio_peaks,
    clip_window,
    describe,
    frame_motion,
    levels_db,
    percentile_rank,
    rolling_median,
    window_motion,
)
from app.jobs.context import JobContext
from app.jobs.deps import Deps
from app.jobs.errors import PermanentJobError
from app.jobs.highlight_job import highlight_detect
from app.queue.redis_queue import JobRecord

from .conftest import FFMPEG, FFPROBE
from .test_media import ORG, PROJECT, SRC, LocalStorage, make_repo, needs_ffmpeg

RATE = 8000


def tone(seconds: float, amplitude: float) -> Any:
    t = np.arange(int(seconds * RATE), dtype=np.float32) / RATE
    return amplitude * np.sin(2 * np.pi * 440 * t)


# -- maths -------------------------------------------------------------------------
def test_levels_db_measures_loudness_per_half_second() -> None:
    levels = levels_db(np.concatenate([tone(1.0, 1.0), tone(1.0, 0.1)]), RATE)
    assert len(levels) == 4
    assert levels[0] == pytest.approx(-3.0, abs=0.2)  # full-scale sine is -3 dBFS
    assert levels[3] == pytest.approx(-23.0, abs=0.2)  # 10x quieter is 20 dB lower
    assert levels_db(np.zeros(10), RATE).size == 0  # shorter than one block


def test_rolling_median_ignores_short_spikes() -> None:
    x = np.zeros(21, dtype=np.float32)
    x[10] = 100
    assert rolling_median(x, 5)[10] == 0


def test_audio_peaks_finds_a_sudden_loud_moment() -> None:
    hop_levels = np.full(600, -30.0, dtype=np.float32)  # 5 minutes of steady game sound
    hop_levels[200:206] = -12.0  # a 3-second explosion at 100 s
    peaks = audio_peaks(hop_levels, 5)
    assert 99 <= peaks[0].seconds <= 104
    assert peaks[0].score > 0.98 and peaks[0].excitement > 10


def test_audio_peaks_are_spread_out_and_skip_silence() -> None:
    hop_levels = np.full(600, -30.0, dtype=np.float32)
    hop_levels[200:206] = -12.0
    hop_levels[220:226] = -12.0  # 10 s later: the same moment
    hop_levels[400:406] = -60.0  # silence is never a highlight, however it compares
    peaks = audio_peaks(hop_levels, 5)
    assert all(abs(a.seconds - b.seconds) >= 40 for i, a in enumerate(peaks) for b in peaks[i + 1 :])
    assert all(not 199 <= p.seconds <= 204 for p in peaks[1:])  # the burst counted once
    assert audio_peaks(np.zeros(2), 5) == []


def test_window_motion_ignores_a_single_cut() -> None:
    still = np.full(24, 2.0, dtype=np.float32)
    cut = still.copy()
    cut[12] = 120.0  # one hard cut between clips
    action = np.full(24, 30.0, dtype=np.float32)  # sustained movement
    assert window_motion(cut) < 5 < window_motion(action)
    assert window_motion(np.zeros(0)) == 0


def test_frame_motion_is_the_mean_change_between_frames() -> None:
    frames = np.stack([np.zeros((4, 4)), np.full((4, 4), 10), np.full((4, 4), 10)]).astype(np.uint8)
    assert list(frame_motion(frames)) == [10.0, 0.0]
    assert frame_motion(frames[:1]).size == 0


def test_clip_window_starts_before_the_peak_and_stays_inside() -> None:
    assert clip_window(100, 600) == (90, 120)
    assert clip_window(3, 600) == (0, 30)
    assert clip_window(595, 600) == (570, 600)
    assert clip_window(10, 20) == (0, 20)  # video shorter than a short


def test_percentile_and_titles() -> None:
    assert percentile_rank(5, [1, 2, 3, 4, 5]) == 1.0
    assert percentile_rank(0, [1, 2]) == 0.0
    assert percentile_rank(1, []) == 0.5
    assert describe(0.95, 0.9) == "Loud, fast action"
    assert describe(0.95, None) == "Sudden loud moment"
    assert describe(0.5, 0.85) == "Fast on-screen action"
    assert describe(0.5, 0.5) == "Lively moment"


# -- the job on a real file --------------------------------------------------------
@pytest.fixture(scope="module")
def burst_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """90 s: steady quiet tone with a loud 3 s burst at 60 s, over a moving test pattern."""
    if not FFMPEG:
        pytest.skip("ffmpeg not installed")
    path = tmp_path_factory.mktemp("hl") / "stream.mp4"
    audio = "sine=frequency=300:duration=90,volume='if(between(t,60,63),1,0.05)':eval=frame"
    video = ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=90"]
    encode = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
    cmd = [FFMPEG, "-v", "error", *video, "-f", "lavfi", "-i", audio, *encode, "-y", str(path)]
    subprocess.run(cmd, check=True)  # noqa: S603
    return path


def detect_ctx(repo: Any, storage: LocalStorage, work: Path) -> JobContext:
    deps = Deps(settings=Settings(ffmpeg_path=FFMPEG, ffprobe_path=FFPROBE), repo=repo, storage=storage)
    job = JobRecord(
        "job-hl",
        JobType.HIGHLIGHT_DETECT,
        {"sourceVideoId": SRC},
        "k",
        1,
        3,
        JobStatus.RUNNING,
        0,
        None,
        None,
        None,
    )
    return JobContext(job=job, work_dir=work, report=lambda _p, _s: None, deps=deps)


@needs_ffmpeg
def test_highlight_detect_finds_the_burst_and_scores_it(burst_video: Path, tmp_path: Path) -> None:
    repo = make_repo()
    repo.sources[SRC].update(status="ready", duration_seconds=90.0, width=640, height=360, fps=30.0)
    result = highlight_detect(detect_ctx(repo, LocalStorage(burst_video), tmp_path))

    assert result["candidates"] >= 1 and result["motionMeasured"] is True
    top_row, top_scores = repo.media_candidates[0]
    assert top_row["detector"] == "media_signals" and top_row["source_video_id"] == SRC
    assert top_row["project_id"] == PROJECT and top_row["organization_id"] == ORG
    assert top_row["start_seconds"] <= 60 <= top_row["end_seconds"]  # the burst is in the short
    assert top_row["end_seconds"] - top_row["start_seconds"] == 30
    assert top_row["title"].endswith("at 1:00") or top_row["title"].endswith("at 1:01")

    by_signal = {s["signal_type"]: s for s in top_scores}
    assert set(by_signal) == {
        "replay_intensity",
        "visual_excitement",
        "audio_excitement",
        "audience_retention",
        "dialogue_context",
    }
    # Measured signals have scores; the rest are unavailable (null), never zero.
    assert (
        by_signal["audio_excitement"]["availability"] == "available"
        and by_signal["audio_excitement"]["score"] > 0.95
    )
    assert by_signal["visual_excitement"]["availability"] == "available"
    for name in ("replay_intensity", "audience_retention", "dialogue_context"):
        assert by_signal[name]["availability"] == "unavailable" and by_signal[name]["score"] is None
    assert top_row["score_coverage"] == pytest.approx(0.45)  # audio 0.20 + visual 0.25 of the weight
    assert {key[1] for key in repo.signals} == {"audio_excitement", "visual_excitement"}


@needs_ffmpeg
def test_highlight_detect_needs_audio_and_a_ready_source(burst_video: Path, tmp_path: Path) -> None:
    repo = make_repo()
    repo.sources[SRC].update(status="ready", duration_seconds=90.0, audio_codec=None)
    with pytest.raises(PermanentJobError, match="no sound"):
        highlight_detect(detect_ctx(repo, LocalStorage(burst_video), tmp_path))

    repo = make_repo()  # still "uploaded", not processed
    with pytest.raises(PermanentJobError, match="still being processed"):
        highlight_detect(detect_ctx(repo, LocalStorage(burst_video), tmp_path))
