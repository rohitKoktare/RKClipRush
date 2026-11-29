"""Job handlers, keyed by job type.

The API rejects job types without a handler (501) instead of queueing work
that nothing can run.
"""

from __future__ import annotations

import platform
from collections.abc import Callable, Mapping
from typing import Any

from app.domain.enums import JobType
from app.jobs.context import JobContext
from app.jobs.discovery_job import public_discovery
from app.jobs.errors import PermanentJobError
from app.jobs.export_job import export_bundle
from app.jobs.highlight_job import highlight_detect
from app.jobs.media_jobs import caption_generate, clip_render, media_extract
from app.jobs.script_job import script_generate
from app.jobs.youtube_jobs import metadata_fetch, retention_fetch
from app.media.ffmpeg import detect_media_tools

Handler = Callable[[JobContext], dict[str, Any]]


def diagnostic(ctx: JobContext) -> dict[str, Any]:
    """End-to-end pipeline check: queue -> worker -> temp storage -> status reporting.

    Payload options (for testing the retry path):
      {"fail": "permanent"}  fail without retry
    """
    if ctx.job.payload.get("fail") == "permanent":
        raise PermanentJobError("Diagnostic asked to fail permanently.", code="diagnostic_forced_failure")

    ctx.progress(20, "Checking media tools")
    tools = detect_media_tools()

    ctx.progress(60, "Writing to temp storage")
    probe = ctx.work_dir / "probe.txt"
    probe.write_text("ok", encoding="utf-8")
    temp_ok = probe.read_text(encoding="utf-8") == "ok"

    ctx.progress(90, "Collecting results")
    return {
        "python": platform.python_version(),
        "platform": platform.platform(terse=True),
        "tempStorage": temp_ok,
        "tools": {name: {"available": t.available, "version": t.version} for name, t in tools.items()},
    }


HANDLERS: Mapping[JobType, Handler] = {
    JobType.DIAGNOSTIC: diagnostic,
    JobType.METADATA_FETCH: metadata_fetch,
    JobType.RETENTION_FETCH: retention_fetch,
    JobType.PUBLIC_DISCOVERY: public_discovery,
    JobType.MEDIA_EXTRACT: media_extract,
    JobType.CAPTION_GENERATE: caption_generate,
    JobType.CLIP_RENDER: clip_render,
    JobType.HIGHLIGHT_DETECT: highlight_detect,
    JobType.SCRIPT_GENERATE: script_generate,
    JobType.EXPORT_BUNDLE: export_bundle,
}
