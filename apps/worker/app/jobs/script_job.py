"""script_generate: draft a voiceover script for a short with the configured AI provider.

payload {projectId, clipId, tone, hint?}

The draft is returned in the job result, timed to the short; nothing is written to captions. The
editor shows it and the creator decides whether to insert it, then edits it like any caption.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.jobs.context import JobContext
from app.jobs.errors import PermanentJobError
from app.jobs.media_jobs import _payload_id
from app.script.writer import TONES, ScriptRequest, time_lines

JOB_TYPE = "script_generate"


def script_generate(ctx: JobContext) -> dict[str, Any]:
    repo = ctx.deps.require_repo()
    writer = ctx.deps.require_script_writer()
    clip_id = _payload_id(ctx, "clipId")
    tone = ctx.job.payload.get("tone", "hype")
    if tone not in TONES:
        raise PermanentJobError("Unknown tone.", code="bad_payload")
    hint = ctx.job.payload.get("hint")
    hint = hint.strip()[:300] if isinstance(hint, str) and hint.strip() else None

    ctx.progress(10, "Loading the short")
    clip = repo.get_clip(clip_id)
    if clip is None:
        raise PermanentJobError("Short not found.", code="clip_not_found")
    duration = float(clip["end_seconds"]) - float(clip["start_seconds"])
    if duration <= 1:
        raise PermanentJobError("The short is too short for a script.", code="bad_clip_range")

    limit = ctx.deps.settings.script_daily_limit
    if writer.provider == "anthropic":
        today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        # This job is already counted, so allow up to and including the limit.
        if repo.count_jobs_since(clip["organization_id"], JOB_TYPE, today) > limit:
            raise PermanentJobError(
                f"This workspace has used today's {limit} AI scripts. Try again tomorrow.",
                code="quota_exceeded",
            )

    project = repo.get_project(clip["project_id"]) or {}
    metadata = project.get("youtube_metadata") or {}
    transcript = tuple(
        str(row["text"]) for row in repo.list_captions(clip_id) if row.get("source") == "transcription"
    )[:40]

    ctx.progress(30, f"Writing the script ({writer.provider})")
    result = writer.write(
        ScriptRequest(
            duration=duration,
            tone=tone,
            video_title=metadata.get("title") if isinstance(metadata, dict) else None,
            clip_title=clip.get("title"),
            hint=hint,
            transcript=transcript,
        )
    )
    ctx.progress(95, "Timing the lines")
    return {
        "lines": time_lines(result.lines, duration),
        "provider": result.provider,
        "model": result.model,
        "usage": result.usage,
        "tone": tone,
    }
