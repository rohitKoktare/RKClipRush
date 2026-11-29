"""export_bundle: put several rendered shorts (and their captions as SRT) into one ZIP.

payload {exportId}

The ZIP goes to the private `exports` bucket at {org}/exports/{export_id}.zip and is kept for
EXPORT_TTL_DAYS; downloads use short-lived signed URLs. Each run first deletes this workspace's
expired ZIPs. MP4s are stored, not re-compressed (they are already compressed).
"""

from __future__ import annotations

import zipfile
from datetime import UTC, datetime, timedelta
from typing import Any

from app.export.bundle import entry_names, srt
from app.jobs.context import JobContext
from app.jobs.errors import JobError, PermanentJobError
from app.jobs.media_jobs import _payload_id

EXPORT_TTL_DAYS = 7
MAX_EXPORT_BYTES = 4 * 1024**3  # the exports bucket allows 5 GiB per file

README_FOOTER = (
    "\n\nEach short is 1080x1920 H.264/AAC with captions burned in. The .srt files hold the same\n"
    "captions as text, for platforms that take captions separately.\n"
)


def _expire_old(ctx: JobContext, organization_id: str, now: datetime) -> int:
    repo = ctx.deps.require_repo()
    storage = ctx.deps.require_storage()
    expired = repo.list_expired_exports(organization_id, now.isoformat())
    paths = [e["storage_path"] for e in expired if e.get("storage_path")]
    if paths:
        storage.remove("exports", paths)
    for e in expired:
        repo.update_export(e["id"], {"status": "expired", "storage_path": None})
    return len(expired)


def export_bundle(ctx: JobContext) -> dict[str, Any]:
    repo = ctx.deps.require_repo()
    storage = ctx.deps.require_storage()
    export_id = _payload_id(ctx, "exportId")

    ctx.progress(3, "Loading export")
    export = repo.get_export(export_id)
    if export is None:
        raise PermanentJobError("Export not found.", code="export_missing")
    org = export["organization_id"]
    now = datetime.now(UTC)
    expired = _expire_old(ctx, org, now)
    repo.update_export(export_id, {"status": "processing", "error_message": None})

    try:
        clips = [c for c in repo.list_export_clips(export_id) if c.get("organization_id") == org]
        rendered = [c for c in clips if c.get("status") == "rendered" and c.get("storage_path")]
        if not rendered:
            raise PermanentJobError("None of the chosen shorts are rendered yet.", code="nothing_to_export")

        names = entry_names(str(c.get("title") or "short") for c in rendered)
        out = ctx.work_dir / f"{export_id}.zip"
        total = 0
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
            for i, (clip, name) in enumerate(zip(rendered, names, strict=True)):
                ctx.progress(5 + int(85 * i / len(rendered)), f"Adding {i + 1} of {len(rendered)}")
                mp4 = ctx.work_dir / f"{name}.mp4"
                storage.download("clip-renders", clip["storage_path"], mp4)
                total += mp4.stat().st_size
                if total > MAX_EXPORT_BYTES:
                    raise PermanentJobError(
                        "The export is over 4 GB. Choose fewer shorts.", code="export_too_large"
                    )
                archive.write(mp4, f"{name}.mp4")
                mp4.unlink()
                captions = srt(repo.list_captions(clip["id"]))
                if captions:
                    archive.writestr(f"{name}.srt", captions)
            listing = "\n".join(
                f"{n}.mp4  {c.get('title') or ''}" for n, c in zip(names, rendered, strict=True)
            )
            stamp = now.strftime("%Y-%m-%d %H:%M UTC")
            archive.writestr(
                "README.txt", f"Exported from ClipRush AI on {stamp}\n\n{listing}{README_FOOTER}"
            )

        ctx.progress(92, "Uploading")
        path = f"{org}/exports/{export_id}.zip"
        storage.upload("exports", path, out, "application/zip")
        size = out.stat().st_size
        repo.update_export(
            export_id,
            {
                "status": "ready",
                "storage_path": path,
                "size_bytes": size,
                "expires_at": (now + timedelta(days=EXPORT_TTL_DAYS)).isoformat(),
                "error_message": None,
            },
        )
    except JobError as exc:
        repo.update_export(export_id, {"status": "failed", "error_message": str(exc)[:500]})
        raise
    return {
        "clips": len(rendered),
        "skipped": len(clips) - len(rendered),
        "sizeBytes": size,
        "expiredRemoved": expired,
    }
