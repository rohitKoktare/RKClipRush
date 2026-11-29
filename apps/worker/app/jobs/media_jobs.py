"""Media jobs: probe an upload, transcribe a clip, render a short.

All three are idempotent (they overwrite their own outputs), so at-least-once
delivery is safe. Source videos are read through signed URLs, so only the part
of the file a clip needs is fetched.

  media_extract     payload {sourceVideoId}  ffprobe the upload, mark it ready
  caption_generate  payload {clipId}         speech -> word-timed captions
  clip_render       payload {clipId}         1080x1920 H.264 MP4 with burned-in captions
"""

from __future__ import annotations

from typing import Any

from app.captions.ass import Segment, Word, build_ass, merge_style
from app.jobs.context import JobContext
from app.jobs.errors import JobError, PermanentJobError, RetryableJobError
from app.media import ffmpeg as media

MAX_CLIP_SECONDS = 61.0
SOURCE_URL_SECONDS = 4 * 3600


def _payload_id(ctx: JobContext, key: str) -> str:
    value = ctx.job.payload.get(key)
    if not isinstance(value, str) or not value:
        raise PermanentJobError(f"Job payload is missing {key}.", code="bad_payload")
    return value


def _ready_source(ctx: JobContext, clip: dict[str, Any]) -> dict[str, Any]:
    source_id = clip.get("source_video_id")
    if not source_id:
        raise PermanentJobError("This clip has no source video. Upload one first.", code="no_source")
    source = ctx.deps.require_repo().get_source_video(source_id)
    if source is None:
        raise PermanentJobError("Source video not found.", code="source_missing")
    if source.get("status") != "ready":
        raise PermanentJobError("The source video is still being processed.", code="source_not_ready")
    return source


def _clip_window(clip: dict[str, Any], source: dict[str, Any]) -> tuple[float, float]:
    start, end = float(clip["start_seconds"]), float(clip["end_seconds"])
    duration = end - start
    if duration <= 0 or duration > MAX_CLIP_SECONDS:
        raise PermanentJobError("The clip must be between 0 and 60 seconds long.", code="bad_clip_range")
    limit = float(source.get("duration_seconds") or 0)
    if limit and start >= limit:
        raise PermanentJobError("The clip starts after the end of the source video.", code="bad_clip_range")
    return start, min(duration, limit - start) if limit else duration


# -- media_extract -----------------------------------------------------------------
def media_extract(ctx: JobContext) -> dict[str, Any]:
    repo = ctx.deps.require_repo()
    storage = ctx.deps.require_storage()
    _ffmpeg, ffprobe = ctx.deps.require_ffmpeg()
    source_id = _payload_id(ctx, "sourceVideoId")

    ctx.progress(10, "Loading upload")
    source = repo.get_source_video(source_id)
    if source is None:
        raise PermanentJobError("Source video not found.", code="source_missing")
    repo.update_source_video(source_id, {"status": "probing", "error_message": None})

    try:
        ctx.progress(30, "Reading the file")
        url = storage.signed_url(source["storage_bucket"], source["storage_path"], SOURCE_URL_SECONDS)
        info = media.probe(ffprobe, url)
        if not info.has_video or info.duration_seconds <= 0:
            raise PermanentJobError("This file has no video stream.", code="no_video_stream")
    except RetryableJobError:
        repo.update_source_video(source_id, {"status": "uploaded"})  # let the retry start clean
        raise
    except JobError as exc:
        repo.update_source_video(source_id, {"status": "failed", "error_message": str(exc)[:500]})
        raise

    ctx.progress(85, "Saving details")
    repo.update_source_video(
        source_id,
        {
            "status": "ready",
            "duration_seconds": round(info.duration_seconds, 3),
            "width": info.width,
            "height": info.height,
            "fps": info.fps,
            "video_codec": info.video_codec,
            "audio_codec": info.audio_codec,
            "error_message": None,
        },
    )
    # A ready source means shorts can be made: move the project on from "awaiting source".
    project = repo.get_project(source["project_id"]) if source.get("project_id") else None
    if project and project.get("status") in ("draft", "awaiting_source"):
        repo.update_project(project["id"], {"status": "ready_for_review"})
    return {
        "durationSeconds": round(info.duration_seconds, 1),
        "width": info.width,
        "height": info.height,
        "fps": info.fps,
        "hasAudio": info.audio_codec is not None,
    }


# -- caption_generate --------------------------------------------------------------
def caption_generate(ctx: JobContext) -> dict[str, Any]:
    repo = ctx.deps.require_repo()
    storage = ctx.deps.require_storage()
    ffmpeg, _ffprobe = ctx.deps.require_ffmpeg()
    transcriber = ctx.deps.require_transcriber()
    clip_id = _payload_id(ctx, "clipId")

    ctx.progress(5, "Loading clip")
    clip = repo.get_clip(clip_id)
    if clip is None:
        raise PermanentJobError("Clip not found.", code="clip_not_found")
    source = _ready_source(ctx, clip)
    start, duration = _clip_window(clip, source)

    ctx.progress(15, "Extracting audio")
    url = storage.signed_url(source["storage_bucket"], source["storage_path"], SOURCE_URL_SECONDS)
    wav = ctx.work_dir / "audio.wav"
    media.extract_audio(ffmpeg, url, start, duration, wav)

    ctx.progress(35, "Listening (first run downloads the speech model)")
    segments = transcriber.transcribe(wav, ctx.deps.settings.whisper_language)

    ctx.progress(90, "Saving captions")
    rows: list[dict[str, Any]] = []
    for index, seg in enumerate(segments):
        seg_start = min(max(seg.start, 0.0), duration)
        seg_end = min(max(seg.end, seg_start + 0.1), duration + 0.1)
        words = [
            {
                "word": w.word,
                "start": round(min(w.start, duration), 3),
                "end": round(min(w.end, duration + 0.1), 3),
            }
            for w in seg.words
        ]
        rows.append(
            {
                "organization_id": clip["organization_id"],
                "clip_id": clip_id,
                "segment_index": index,
                "start_seconds": round(seg_start, 3),
                "end_seconds": round(seg_end, 3),
                "text": seg.text[:500],
                "words": words,
                "source": "transcription",
            }
        )
    repo.replace_captions(clip_id, rows)
    return {"segments": len(rows), "words": sum(len(r["words"]) for r in rows), "speechFound": bool(rows)}


# -- clip_render -------------------------------------------------------------------
def _segments_from_rows(rows: list[dict[str, Any]]) -> list[Segment]:
    return [
        Segment(
            float(r["start_seconds"]),
            float(r["end_seconds"]),
            str(r["text"]),
            tuple(Word(str(w["word"]), float(w["start"]), float(w["end"])) for w in (r.get("words") or [])),
        )
        for r in rows
    ]


def clip_render(ctx: JobContext) -> dict[str, Any]:
    repo = ctx.deps.require_repo()
    storage = ctx.deps.require_storage()
    ffmpeg, _ffprobe = ctx.deps.require_ffmpeg()
    clip_id = _payload_id(ctx, "clipId")

    ctx.progress(3, "Loading clip")
    clip = repo.get_clip(clip_id)
    if clip is None:
        raise PermanentJobError("Clip not found.", code="clip_not_found")
    source = _ready_source(ctx, clip)
    start, duration = _clip_window(clip, source)
    width, height = source.get("width"), source.get("height")
    if not width or not height:
        raise PermanentJobError("The source video has no known size. Re-process it.", code="source_not_ready")

    template_style = (
        repo.get_caption_template_style(clip["caption_template_id"])
        if clip.get("caption_template_id")
        else None
    )
    style = merge_style(template_style, clip.get("caption_style"))
    segments = _segments_from_rows(repo.list_captions(clip_id))
    crop = clip.get("crop") or {}
    mode = crop.get("mode", "fill")
    if mode not in ("fill", "fit"):
        raise PermanentJobError("Unknown framing mode.", code="bad_crop")

    repo.update_clip(clip_id, {"status": "rendering", "error_message": None})
    try:
        fps = media.output_fps(float(source["fps"]) if source.get("fps") else None)
        ass_name = None
        if segments:
            (ctx.work_dir / "captions.ass").write_text(build_ass(segments, style), encoding="utf-8")
            ass_name = "captions.ass"
        video_filter = media.build_video_filter(
            mode=mode,
            width=int(width),
            height=int(height),
            center_x=float(crop.get("centerX", 0.5)),
            fps=fps,
            ass_name=ass_name,
            fonts_dir=ctx.deps.settings.caption_fonts_dir,
        )

        ctx.progress(8, "Preparing")
        url = storage.signed_url(source["storage_bucket"], source["storage_path"], SOURCE_URL_SECONDS)
        out = ctx.work_dir / "short.mp4"
        media.render_short(
            ffmpeg,
            url,
            out,
            start=start,
            duration=duration,
            video_filter=video_filter,
            cwd=ctx.work_dir,
            on_progress=lambda f: ctx.progress(10 + int(f * 78), "Rendering 1080x1920"),
        )

        ctx.progress(90, "Making thumbnail")
        thumb = ctx.work_dir / "thumb.jpg"
        media.make_thumbnail(ffmpeg, out, thumb, min(1.0, duration / 2))

        ctx.progress(94, "Saving")
        base = f"{clip['organization_id']}/{clip['project_id']}/{clip_id}"
        storage.upload("clip-renders", f"{base}.mp4", out, "video/mp4")
        storage.upload("clip-renders", f"{base}.jpg", thumb, "image/jpeg")
        repo.update_clip(
            clip_id,
            {
                "status": "rendered",
                "storage_path": f"{base}.mp4",
                "thumbnail_path": f"{base}.jpg",
                "output_fps": fps,
                "error_message": None,
            },
        )
    except JobError as exc:
        repo.update_clip(clip_id, {"status": "failed", "error_message": str(exc)[:500]})
        raise
    except Exception as exc:
        repo.update_clip(clip_id, {"status": "failed", "error_message": f"{type(exc).__name__}: {exc}"[:500]})
        raise

    return {
        "path": f"{base}.mp4",
        "durationSeconds": round(duration, 2),
        "fps": fps,
        "captionSegments": len(segments),
        "mode": mode,
        "sizeBytes": out.stat().st_size,
    }
