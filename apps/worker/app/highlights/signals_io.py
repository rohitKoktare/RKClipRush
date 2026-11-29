"""Reads the raw signals for highlight detection from a video with FFmpeg.

Audio is streamed and reduced to loudness blocks as it arrives, so a multi-hour stream never sits
in memory. Motion is read only for short windows (seeking first), at 2 frames per second and
64x36 grayscale, which is all frame-difference motion needs.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from typing import Any

from app.highlights.detect import HOP_SECONDS, levels_db
from app.jobs.errors import PermanentJobError
from app.media.ffmpeg import input_args

AUDIO_RATE = 8000
MOTION_FPS = 2
MOTION_W, MOTION_H = 64, 36


def read_audio_levels(
    ffmpeg: str,
    source: str,
    duration: float,
    on_progress: Callable[[float], None] | None = None,
    timeout: float = 3600.0,
) -> Any:
    """Loudness (dBFS) of every HOP_SECONDS block of the whole audio track."""
    import numpy as np

    block = int(AUDIO_RATE * HOP_SECONDS) * 2  # bytes per hop (16-bit mono)
    chunk = block * 120  # one minute per read
    cmd = [ffmpeg, "-v", "error", "-nostdin", *input_args(source), "-i", source]
    cmd += ["-vn", "-ac", "1", "-ar", str(AUDIO_RATE), "-f", "s16le", "-"]
    levels: list[Any] = []
    leftover = b""
    read = 0
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)  # noqa: S603
    try:
        assert proc.stdout is not None
        while True:
            data = proc.stdout.read(chunk)
            if not data:
                break
            data = leftover + data
            usable = len(data) // block * block
            leftover = data[usable:]
            if usable:
                samples = np.frombuffer(data[:usable], dtype="<i2").astype(np.float32) / 32768.0
                levels.append(levels_db(samples, AUDIO_RATE))
                read += usable
                if on_progress and duration > 0:
                    on_progress(min(1.0, read / 2 / AUDIO_RATE / duration))
        _, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        raise PermanentJobError("Reading the audio timed out.", code="ffmpeg_timeout") from exc
    if proc.returncode != 0:
        tail = err.decode("utf-8", errors="replace").strip()[-300:]
        raise PermanentJobError(f"Could not read the audio: {tail}", code="ffmpeg_failed")
    return np.concatenate(levels) if levels else np.zeros(0, dtype=np.float32)


def read_motion(ffmpeg: str, source: str, start: float, length: float, timeout: float = 600.0) -> Any:
    """Frame-to-frame motion for [start, start + length), MOTION_FPS values per second."""
    import numpy as np

    from app.highlights.detect import frame_motion

    cmd = [
        ffmpeg,
        "-v",
        "error",
        "-nostdin",
        *input_args(source),
        "-ss",
        f"{max(0.0, start):.2f}",
        "-i",
        source,
    ]
    cmd += [
        "-t",
        f"{length:.2f}",
        "-an",
        "-vf",
        f"fps={MOTION_FPS},scale={MOTION_W}:{MOTION_H}:flags=area,format=gray",
    ]
    cmd += ["-f", "rawvideo", "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)  # noqa: S603
    except subprocess.TimeoutExpired as exc:
        raise PermanentJobError("Reading the video timed out.", code="ffmpeg_timeout") from exc
    if proc.returncode != 0:
        tail = proc.stderr.decode("utf-8", errors="replace").strip()[-300:]
        raise PermanentJobError(f"Could not read the video: {tail}", code="ffmpeg_failed")
    frame = MOTION_W * MOTION_H
    count = len(proc.stdout) // frame
    frames = np.frombuffer(proc.stdout[: count * frame], dtype=np.uint8).reshape(count, MOTION_H, MOTION_W)
    return frame_motion(frames)
