"""FFmpeg / FFprobe: discovery, probing, 9:16 planning and rendering.

Commands are always run with an argument list, never a shell string, so file
names and URLs cannot inject commands. Remote inputs (signed storage URLs) are
restricted with -protocol_whitelist to plain file/http(s) access.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.jobs.errors import PermanentJobError, RetryableJobError

PROTOCOLS = "file,http,https,tcp,tls,crypto"
# FFmpeg tools write UTF-8 (file titles and tags can contain any character), so every subprocess here
# decodes with encoding="utf-8". The platform default (cp1252 on Windows) crashed on such files
# and looked like "no video stream".
OUT_W, OUT_H = 1080, 1920


# -- discovery ---------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class ToolInfo:
    name: str
    path: str | None
    version: str | None

    @property
    def available(self) -> bool:
        return self.path is not None and self.version is not None


def detect_tool(name: str, configured: str | None = None, timeout: float = 5.0) -> ToolInfo:
    path = configured or shutil.which(name)
    if path is None:
        return ToolInfo(name=name, path=None, version=None)
    try:
        proc = subprocess.run(  # noqa: S603 - fixed binary, argument list only
            [path, "-hide_banner", "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ToolInfo(name=name, path=path, version=None)
    first_line = proc.stdout.splitlines()[0] if proc.stdout else ""
    parts = first_line.split()
    version = parts[2] if len(parts) >= 3 and parts[1] == "version" else None
    return ToolInfo(name=name, path=path, version=version)


def detect_media_tools(ffmpeg: str | None = None, ffprobe: str | None = None) -> dict[str, ToolInfo]:
    return {"ffmpeg": detect_tool("ffmpeg", ffmpeg), "ffprobe": detect_tool("ffprobe", ffprobe)}


# -- probing -----------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class MediaInfo:
    duration_seconds: float
    width: int | None
    height: int | None
    fps: float | None
    video_codec: str | None
    audio_codec: str | None

    @property
    def has_video(self) -> bool:
        return self.width is not None and self.height is not None


def _fps(rate: str | None) -> float | None:
    if not rate or "/" not in rate:
        return None
    num, _, den = rate.partition("/")
    try:
        value = float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        return None
    return round(value, 3) if value > 0 else None


def parse_probe(data: Mapping[str, Any]) -> MediaInfo:
    streams = data.get("streams") or []
    videos = [s for s in streams if s.get("codec_type") == "video"]
    # Cover art (an attached picture, often a PNG/JPEG) is listed as a video stream; skip it.
    real = [s for s in videos if not (s.get("disposition") or {}).get("attached_pic")]
    video = (real or videos or [None])[0]
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    raw_duration = (data.get("format") or {}).get("duration") or (video or {}).get("duration")
    try:
        duration = float(raw_duration or 0)
    except (TypeError, ValueError):
        duration = 0.0
    return MediaInfo(
        duration_seconds=duration if math.isfinite(duration) else 0.0,
        width=int(video["width"]) if video and video.get("width") else None,
        height=int(video["height"]) if video and video.get("height") else None,
        fps=_fps((video or {}).get("avg_frame_rate")) or _fps((video or {}).get("r_frame_rate")),
        video_codec=(video or {}).get("codec_name"),
        audio_codec=(audio or {}).get("codec_name"),
    )


def input_args(source: str) -> list[str]:
    """Options that must precede `-i source` (remote sources are limited to plain web protocols)."""
    return ["-protocol_whitelist", PROTOCOLS] if "://" in source else []


def probe(ffprobe: str, source: str, timeout: float = 120.0) -> MediaInfo:
    cmd = [
        ffprobe,
        "-v",
        "error",
        *input_args(source),
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        source,
    ]
    try:
        proc = subprocess.run(  # noqa: S603
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RetryableJobError("ffprobe timed out reading the source.", code="ffprobe_timeout") from exc
    if proc.returncode != 0:
        raise PermanentJobError(
            f"ffprobe could not read this file: {proc.stderr.strip()[-300:]}", code="unreadable_media"
        )
    return parse_probe(json.loads(proc.stdout or "{}"))


# -- 9:16 planning -----------------------------------------------------------------
def _even(value: float) -> int:
    """Largest even integer <= value, at least 2 (a size)."""
    return max(2, int(value) // 2 * 2)


def _even_offset(value: float) -> int:
    """Largest even integer <= value, at least 0 (a position)."""
    return max(0, int(value) // 2 * 2)


def plan_crop(
    width: int, height: int, center_x: float = 0.5, aspect: tuple[int, int] = (OUT_W, OUT_H)
) -> tuple[int, int, int, int]:
    """Largest window of the given aspect (default 9:16) inside the frame: (crop_w, crop_h, x, y), all even.

    `center_x` in [0, 1] slides the window across the frame (0 = left edge).
    Sources already narrower than the aspect are cropped vertically instead.
    """
    aw, ah = aspect
    center_x = min(1.0, max(0.0, center_x))
    if width * ah >= height * aw:  # wider than the aspect: use full height
        crop_h = _even(height)
        crop_w = min(_even(height * aw / ah), _even(width))
    else:  # narrower than the aspect: use full width
        crop_w = _even(width)
        crop_h = min(_even(width * ah / aw), _even(height))
    x = _even_offset((width - crop_w) * center_x) if width > crop_w else 0
    y = _even_offset((height - crop_h) / 2) if height > crop_h else 0
    return crop_w, crop_h, x, y


def output_fps(source_fps: float | None) -> int:
    """Spec: 30 or 60 fps depending on the source."""
    return 60 if source_fps is not None and source_fps >= 50 else 30


def _escape(value: str, chars: str) -> str:
    return "".join("\\" + c if c in chars else c for c in value)


def escape_filter_value(value: str) -> str:
    """Escapes a path for a filter option inside -filter_complex.

    ffmpeg parses the graph twice: first the graph syntax (brackets, commas,
    semicolons), then each filter's `key=value:key=value` options (colons).
    A Windows path such as C:/fonts therefore needs escaping at both levels,
    innermost first.
    """
    path = value.replace("\\", "/")
    option_level = _escape(path, "\\:'")  # filter option syntax: key=value:key=value
    return _escape(option_level, "\\'[],;")  # filtergraph syntax


SCALE = "flags=lanczos+accurate_rnd+full_chroma_int"
BALANCED_ASPECT = (4, 5)


def sharpen_filter(scale_factor: float) -> str:
    """Mild luma sharpening after enlarging a frame; nothing when it is not enlarged.

    Enlarging softens detail, so the amount grows with the enlargement (capped so it never halos).
    """
    if scale_factor <= 1.08:
        return ""
    amount = min(0.9, 0.3 + 0.4 * (scale_factor - 1.0))
    return f",unsharp=luma_msize_x=5:luma_msize_y=5:luma_amount={amount:.2f}:chroma_amount=0"


def _blurred_background() -> str:
    """Blurred, frame-filling copy of the video. Blurred at quarter size and then enlarged: it looks
    the same (it is blurred anyway) and costs a fraction of blurring every full-size frame."""
    w, h = OUT_W // 4, OUT_H // 4
    return (
        f"[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=8:3,"
        f"scale={OUT_W}:{OUT_H}:flags=bicubic[bg]"
    )


def build_video_filter(
    *,
    mode: str,
    width: int,
    height: int,
    center_x: float,
    fps: int,
    ass_name: str | None,
    fonts_dir: str | None,
) -> str:
    """Filter graph that produces a 1080x1920 frame with optional burned-in captions.

    mode "fill":     crop a 9:16 window out of the frame and scale it up. Loses the sides and enlarges
                     the most (1.8x for a 16:9 source), so it is sharpened.
    mode "balanced": crop a 4:5 window (more of the scene, enlarged only 1.25x for a 16:9 source) and
                     centre it over a blurred copy of the frame.
    mode "fit":      keep the whole frame, centred over a blurred copy of itself. Sharpest.
    """
    if mode == "fit":
        graph = (
            f"[0:v]split[a][b];{_blurred_background()};"
            f"[b]scale={OUT_W}:-2:{SCALE}{sharpen_filter(OUT_W / width)}[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,fps={fps}"
        )
    elif mode == "balanced":
        cw, ch, x, y = plan_crop(width, height, center_x, BALANCED_ASPECT)
        out_h = OUT_W * BALANCED_ASPECT[1] // BALANCED_ASPECT[0]  # 1350
        graph = (
            f"[0:v]split[a][b];{_blurred_background()};"
            f"[b]crop={cw}:{ch}:{x}:{y},scale={OUT_W}:{out_h}:{SCALE}{sharpen_filter(OUT_W / cw)}[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,fps={fps}"
        )
    elif mode == "fill":
        cw, ch, x, y = plan_crop(width, height, center_x)
        graph = (
            f"[0:v]crop={cw}:{ch}:{x}:{y},scale={OUT_W}:{OUT_H}:{SCALE}{sharpen_filter(OUT_W / cw)},fps={fps}"
        )
    else:
        raise ValueError("mode must be 'fill', 'balanced' or 'fit'")
    if ass_name:
        subs = f"subtitles=filename={escape_filter_value(ass_name)}"
        if fonts_dir:
            subs += f":fontsdir={escape_filter_value(fonts_dir)}"
        graph += f",{subs}"
    return graph + ",format=yuv420p[v]"


# -- running -----------------------------------------------------------------------
def run_ffmpeg(
    ffmpeg: str,
    args: list[str],
    *,
    cwd: Path | None = None,
    duration_seconds: float | None = None,
    on_progress: Callable[[float], None] | None = None,
    timeout: float = 3600.0,
) -> None:
    """Runs ffmpeg and reports progress as a 0..1 fraction of `duration_seconds`."""
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-progress", "pipe:1", "-nostats", *args]
    with tempfile.TemporaryFile() as err:
        try:
            proc = subprocess.Popen(  # noqa: S603
                cmd,
                cwd=cwd,
                stdout=subprocess.PIPE,
                stderr=err,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except OSError as exc:
            raise PermanentJobError(f"Could not start ffmpeg: {exc}", code="ffmpeg_missing") from exc
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and on_progress and duration_seconds and value.lstrip("-").isdigit():
                    on_progress(min(1.0, max(0.0, int(value) / 1_000_000 / duration_seconds)))
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            raise PermanentJobError("ffmpeg timed out.", code="ffmpeg_timeout") from exc
        if proc.returncode != 0:
            err.seek(0)
            tail = err.read().decode(errors="replace").strip()[-500:]
            raise PermanentJobError(f"ffmpeg failed: {tail}", code="ffmpeg_failed")


def extract_audio(
    ffmpeg: str, source: str, start: float, duration: float, out_wav: Path, *, timeout: float = 600.0
) -> None:
    """16 kHz mono PCM, the format speech recognition expects."""
    args = [
        *input_args(source),
        "-ss",
        f"{start:.3f}",
        "-i",
        source,
        "-t",
        f"{duration:.3f}",
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        "-y",
        str(out_wav),
    ]
    run_ffmpeg(ffmpeg, args, timeout=timeout)


def render_short(
    ffmpeg: str,
    source: str,
    out_mp4: Path,
    *,
    start: float,
    duration: float,
    video_filter: str,
    cwd: Path,
    audio_filter: str | None = None,
    extra_inputs: Sequence[Sequence[str]] = (),
    preset: str = "veryfast",
    crf: int = 17,
    on_progress: Callable[[float], None] | None = None,
) -> None:
    """H.264 + AAC MP4, faststart, 1080x1920.

    `audio_filter` is a filtergraph fragment ending in [aout] that may read the source
    (input 0) and `extra_inputs` (each a list of input options ending with "-i", path),
    numbered from 1 in order. Without it the short is silent.
    """
    inputs: list[str] = [*input_args(source), "-ss", f"{start:.3f}", "-i", source]
    for extra in extra_inputs:
        inputs.extend(extra)
    graph = video_filter if audio_filter is None else f"{video_filter};{audio_filter}"
    audio_args = (
        ["-an"] if audio_filter is None else ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    )
    args = [
        *inputs,
        "-t",
        f"{duration:.3f}",
        "-filter_complex",
        graph,
        "-map",
        "[v]",
        *audio_args,
        "-c:v",
        "libx264",
        "-preset",
        preset,
        "-crf",
        str(crf),
        # Cap spikes (fast 60 fps action) so the file stays easy to upload and play.
        "-maxrate",
        "20M",
        "-bufsize",
        "40M",
        "-profile:v",
        "high",
        # Tag the colour space explicitly so players do not guess (HD video is BT.709).
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_range",
        "tv",
        "-movflags",
        "+faststart",
        "-y",
        str(out_mp4),
    ]
    run_ffmpeg(ffmpeg, args, cwd=cwd, duration_seconds=duration, on_progress=on_progress)


def make_thumbnail(ffmpeg: str, video: Path, out_jpg: Path, at_seconds: float) -> None:
    args = [
        "-ss",
        f"{at_seconds:.3f}",
        "-i",
        str(video),
        "-frames:v",
        "1",
        "-vf",
        "scale=360:-2",
        "-q:v",
        "4",
        "-y",
        str(out_jpg),
    ]
    run_ffmpeg(ffmpeg, args, timeout=120.0)
