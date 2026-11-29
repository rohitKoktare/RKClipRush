"""YouTube jobs: metadata_fetch and retention_fetch (Modules A and B).

Both are idempotent (all writes are upserts keyed by project), so at-least-once
delivery is safe.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from app.domain.enums import SignalAvailability, SignalType
from app.jobs.context import JobContext
from app.jobs.errors import PermanentJobError
from app.replay.retention import (
    RetentionReportError,
    detect_retention_spikes,
    parse_retention_report,
    to_timestamps,
)
from app.security.token_cipher import TokenCipherError
from app.youtube.google_api import ReauthRequiredError

PROVIDER = "youtube_analytics"
# Analytics API data starts on this date; earlier start dates are rejected.
ANALYTICS_EPOCH = date(2005, 2, 14)

NOT_OWN_CHANNEL = (
    "This video is not on a connected channel. YouTube only provides retention data to the channel "
    "owner, and replay timestamps are not available through official APIs."
)
NO_DATA_YET = (
    "YouTube has no retention data for this video yet. Analytics usually lag 24-48 hours and need "
    "enough views."
)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _project_id(ctx: JobContext) -> str:
    project_id = ctx.job.payload.get("projectId")
    if not isinstance(project_id, str) or not project_id:
        raise PermanentJobError("Job payload is missing projectId.", code="bad_payload")
    return project_id


def _signal_rows(
    project: dict[str, Any],
    job_id: str,
    availability: SignalAvailability,
    *,
    reason: str | None = None,
    summaries: dict[SignalType, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Rows for the two YouTube-derived signals: audience retention and replay intensity."""
    now = _now_iso()
    return [
        {
            "organization_id": project["organization_id"],
            "project_id": project["id"],
            "job_id": job_id,
            "signal_type": signal.value,
            "availability": availability.value,
            "provider": PROVIDER,
            "reason": reason,
            "summary": (summaries or {}).get(signal, {}),
            "computed_at": now,
        }
        for signal in (SignalType.AUDIENCE_RETENTION, SignalType.REPLAY_INTENSITY)
    ]


def metadata_fetch(ctx: JobContext) -> dict[str, Any]:
    repo = ctx.deps.require_repo()
    youtube = ctx.deps.require_youtube()
    project_id = _project_id(ctx)

    ctx.progress(10, "Loading project")
    project = repo.get_project(project_id)
    if project is None:
        raise PermanentJobError("Project not found.", code="project_not_found")
    video_id = project.get("youtube_video_id")
    if not video_id:
        raise PermanentJobError("This project has no YouTube link.", code="no_youtube_link")

    ctx.progress(40, "Calling YouTube Data API")
    meta = youtube.get_video(video_id)
    if meta is None:
        raise PermanentJobError(
            "YouTube returned no video for this link. It may be private, removed or mistyped.",
            code="youtube_video_unavailable",
        )

    ctx.progress(75, "Saving metadata")
    connection_id = repo.find_connection_id(project["organization_id"], meta.channel_id)
    repo.update_project(
        project_id,
        {
            "youtube_metadata": meta.to_summary(),
            "metadata_fetched_at": _now_iso(),
            "youtube_connection_id": connection_id,
        },
    )
    if connection_id is None:
        repo.upsert_video_signals(
            _signal_rows(project, ctx.job.id, SignalAvailability.UNAVAILABLE, reason=NOT_OWN_CHANNEL)
        )

    return {
        "videoId": meta.video_id,
        "title": meta.title,
        "durationSeconds": meta.duration_seconds,
        "ownChannel": connection_id is not None,
    }


def retention_fetch(ctx: JobContext) -> dict[str, Any]:
    repo = ctx.deps.require_repo()
    oauth, cipher = ctx.deps.require_oauth()
    analytics = ctx.deps.require_analytics()
    project_id = _project_id(ctx)

    ctx.progress(5, "Loading project")
    project = repo.get_project(project_id)
    if project is None:
        raise PermanentJobError("Project not found.", code="project_not_found")
    metadata = project.get("youtube_metadata") or {}
    video_id = project.get("youtube_video_id")
    duration = float(metadata.get("durationSeconds") or 0)
    published = str(metadata.get("publishedAt") or "")
    if not video_id or not published:
        raise PermanentJobError("Fetch the video's metadata before its retention.", code="metadata_missing")
    if metadata.get("liveBroadcastContent") in ("live", "upcoming") or duration <= 0:
        raise PermanentJobError(
            "Retention is available once the stream has ended and been processed.", code="video_not_ready"
        )

    connection_id = project.get("youtube_connection_id")
    if not connection_id:
        repo.upsert_video_signals(
            _signal_rows(project, ctx.job.id, SignalAvailability.UNAVAILABLE, reason=NOT_OWN_CHANNEL)
        )
        raise PermanentJobError(NOT_OWN_CHANNEL, code="not_own_channel")

    connection = repo.get_connection(connection_id)
    blob = repo.get_refresh_token_ciphertext(connection_id)
    if connection is None or connection.get("status") != "active" or blob is None:
        raise ReauthRequiredError(
            "The YouTube channel connection is no longer active. Reconnect it in Settings."
        )
    try:
        refresh_token = cipher.decrypt(blob, connection_id)
    except TokenCipherError as exc:
        raise PermanentJobError(
            "Stored YouTube authorisation could not be decrypted (did TOKEN_ENCRYPTION_KEY change?). "
            "Reconnect the channel.",
            code="token_decrypt_failed",
        ) from exc

    ctx.progress(20, "Authorising with Google")
    try:
        access_token = oauth.refresh_access_token(refresh_token)
    except ReauthRequiredError as exc:
        repo.update_connection(connection_id, {"status": "revoked", "last_error": str(exc)})
        raise

    ctx.progress(45, "Fetching audience retention")
    start = max(date.fromisoformat(published[:10]), ANALYTICS_EPOCH)
    end = max(ctx.deps.today(), start)
    report = analytics.retention_report(
        access_token,
        video_id,
        start.isoformat(),
        end.isoformat(),
        ctx.deps.settings.retention_audience_type,
    )
    try:
        points = parse_retention_report(report)
    except RetentionReportError as exc:
        raise PermanentJobError(
            f"Unexpected Analytics API response: {exc}", code="bad_analytics_response"
        ) from exc

    if not points:
        repo.upsert_video_signals(
            _signal_rows(project, ctx.job.id, SignalAvailability.UNAVAILABLE, reason=NO_DATA_YET)
        )
        repo.update_connection(connection_id, {"last_synced_at": _now_iso(), "last_error": None})
        return {"points": 0, "spikes": 0, "available": False}

    ctx.progress(70, "Detecting rewatched moments")
    timed = to_timestamps(points, duration)
    spikes = detect_retention_spikes(timed)

    ctx.progress(85, "Saving retention curve")
    fetched_at = _now_iso()
    repo.upsert_retention_points(
        [
            {
                "organization_id": project["organization_id"],
                "project_id": project_id,
                "youtube_video_id": video_id,
                "elapsed_ratio": p.elapsed_ratio,
                "timestamp_seconds": p.end_seconds,
                "audience_watch_ratio": p.audience_watch_ratio,
                "relative_retention_performance": p.relative_retention_performance,
                "fetched_at": fetched_at,
            }
            for p in timed
        ]
    )
    query = {
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
        "audienceType": ctx.deps.settings.retention_audience_type,
    }
    relative = [
        p.relative_retention_performance for p in timed if p.relative_retention_performance is not None
    ]
    repo.upsert_video_signals(
        _signal_rows(
            project,
            ctx.job.id,
            SignalAvailability.AVAILABLE,
            summaries={
                SignalType.AUDIENCE_RETENTION: {
                    "points": len(timed),
                    "meanWatchRatio": round(sum(p.audience_watch_ratio for p in timed) / len(timed), 4),
                    "meanRelativePerformance": round(sum(relative) / len(relative), 4) if relative else None,
                    "query": query,
                },
                SignalType.REPLAY_INTENSITY: {
                    "method": "retention-spikes-v1",
                    "spikes": [
                        {
                            "startSeconds": s.start_seconds,
                            "endSeconds": s.end_seconds,
                            "peakSeconds": s.peak_seconds,
                            "peakWatchRatio": s.peak_watch_ratio,
                            "peakZ": s.peak_z,
                            "intensity": s.intensity,
                        }
                        for s in spikes
                    ],
                    "query": query,
                },
            },
        )
    )
    repo.update_connection(connection_id, {"last_synced_at": fetched_at, "last_error": None})
    return {"points": len(timed), "spikes": len(spikes), "available": True}
