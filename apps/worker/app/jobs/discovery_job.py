"""public_discovery: find moments worth clipping in any public YouTube video.

Uses only official, public data: the video's metadata and description
(chapters) and its public comments, all through the YouTube Data API. No video
or audio is downloaded. Results are *audience interest* signals, so they are
stored as unverified candidates; visual verification and clipping need an
authorised video file (later milestones).

Idempotent: each run replaces this project's comment-derived candidates.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.discovery.scoring import SCORING_VERSION, Candidate, Mention, discover_moments
from app.discovery.timestamps import extract_timestamps, parse_chapters
from app.jobs.context import JobContext
from app.jobs.errors import PermanentJobError
from app.youtube.google_api import PublicComment

DETECTOR = "comment_timestamps"


def _clock(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


# A comment naming many timestamps is a list, a table of contents or spam, not a
# viewer pointing at one moment. It would inflate every moment it names.
MAX_TIMESTAMPS_PER_COMMENT = 4


def comments_to_mentions(comments: list[PublicComment], duration_seconds: float) -> list[Mention]:
    mentions: list[Mention] = []
    for comment in comments:
        stamps = extract_timestamps(comment.text, duration_seconds)
        if len(stamps) > MAX_TIMESTAMPS_PER_COMMENT:
            continue
        for seconds in stamps:
            mentions.append(
                Mention(
                    author=comment.author,
                    seconds=seconds,
                    likes=comment.likes,
                    replies=comment.replies,
                    text=comment.text,
                )
            )
    return mentions


def _row(project: dict[str, Any], job_id: str, c: Candidate, scored_at: str) -> dict[str, Any]:
    return {
        "organization_id": project["organization_id"],
        "project_id": project["id"],
        "job_id": job_id,
        "start_seconds": c.start_seconds,
        "end_seconds": c.end_seconds,
        "category": c.category,
        "title": f"{c.distinct_authors} viewers point at {_clock(c.peak_seconds)}"[:200],
        "evidence": c.snippets,
        "detector": DETECTOR,
        "final_score": c.final_score,
        "score_coverage": c.coverage,
        "scoring_version": SCORING_VERSION,
        "scoring_weights": c.weights,
        "scored_at": scored_at,
        "discovery": {
            "method": "comment-timestamps",
            "peakSeconds": c.peak_seconds,
            "mentions": c.mentions,
            "distinctAuthors": c.distinct_authors,
            "engagement": c.likes,
            "chapter": c.chapter,
            "breakdown": c.breakdown,
            "categorySource": "comments (unverified)",
        },
    }


def public_discovery(ctx: JobContext) -> dict[str, Any]:
    repo = ctx.deps.require_repo()
    youtube = ctx.deps.require_youtube()
    settings = ctx.deps.settings
    project_id = ctx.job.payload.get("projectId")
    if not isinstance(project_id, str) or not project_id:
        raise PermanentJobError("Job payload is missing projectId.", code="bad_payload")

    ctx.progress(5, "Loading project")
    project = repo.get_project(project_id)
    if project is None:
        raise PermanentJobError("Project not found.", code="project_not_found")
    video_id = project.get("youtube_video_id")
    if not video_id:
        raise PermanentJobError("This project has no YouTube link.", code="no_youtube_link")

    ctx.progress(15, "Reading video details")
    meta = youtube.get_video(video_id)
    if meta is None:
        raise PermanentJobError(
            "YouTube returned no video for this link. It may be private, removed or mistyped.",
            code="youtube_video_unavailable",
        )
    if meta.live_broadcast_content in ("live", "upcoming") or meta.duration_seconds <= 0:
        raise PermanentJobError(
            "Discovery works once the stream has ended and viewers have commented.", code="video_not_ready"
        )
    if not project.get("youtube_metadata"):
        repo.update_project(
            project_id,
            {"youtube_metadata": meta.to_summary(), "metadata_fetched_at": datetime.now(UTC).isoformat()},
        )

    chapters = parse_chapters(meta.description, meta.duration_seconds)

    comments: list[PublicComment] = []
    token: str | None = None
    pages = settings.discovery_max_comment_pages
    try:
        for page in range(pages):
            ctx.progress(20 + int(55 * page / pages), f"Reading comments (page {page + 1} of up to {pages})")
            batch, token = youtube.list_comment_threads(video_id, token)
            comments.extend(batch)
            if not token:
                break
    except PermanentJobError as exc:
        if exc.code != "comments_disabled":
            raise
        repo.replace_discovery_candidates(project_id, [])
        return {"available": False, "reason": "comments_disabled", "comments": 0, "candidates": 0}

    ctx.progress(80, "Clustering timestamps")
    mentions = comments_to_mentions(comments, meta.duration_seconds)
    candidates = discover_moments(
        mentions, chapters, meta.duration_seconds, window_seconds=settings.discovery_window_seconds
    )

    ctx.progress(92, "Saving candidates")
    scored_at = datetime.now(UTC).isoformat()
    repo.replace_discovery_candidates(
        project_id, [_row(project, ctx.job.id, c, scored_at) for c in candidates]
    )
    return {
        "available": True,
        "comments": len(comments),
        "timestampMentions": len(mentions),
        "chapters": len(chapters),
        "candidates": len(candidates),
        "commentPagesRead": min(pages, (len(comments) + 99) // 100),
    }
