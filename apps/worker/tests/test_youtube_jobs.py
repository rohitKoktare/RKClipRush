from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.config import Settings
from app.domain.enums import JobStatus, JobType
from app.jobs.context import JobContext
from app.jobs.deps import Deps
from app.jobs.discovery_job import public_discovery
from app.jobs.errors import PermanentJobError
from app.jobs.youtube_jobs import NO_DATA_YET, NOT_OWN_CHANNEL, metadata_fetch, retention_fetch
from app.queue.redis_queue import JobRecord
from app.youtube.google_api import ReauthRequiredError

from .fakes import (
    CHANNEL,
    ORG,
    PROJECT,
    VIDEO,
    FakeGoogle,
    FakeRepo,
    json_response,
    make_deps,
    retention_body,
    video_body,
)

CONN = "00000000-0000-4000-8000-00000000c011"


def ctx_for(
    job_type: JobType, deps: Deps, tmp_path: Path, payload: dict[str, Any] | None = None
) -> JobContext:
    job = JobRecord(
        id="job-1",
        type=job_type,
        payload={"projectId": PROJECT} if payload is None else payload,
        idempotency_key="k",
        attempts=1,
        max_attempts=3,
        status=JobStatus.RUNNING,
        progress=0,
        stage=None,
        error_code=None,
        error_message=None,
    )
    return JobContext(job=job, work_dir=tmp_path, report=lambda _p, _s: None, deps=deps)


def project(**overrides: Any) -> dict[str, Any]:
    return {
        "id": PROJECT,
        "organization_id": ORG,
        "youtube_video_id": VIDEO,
        "youtube_metadata": None,
        "youtube_connection_id": None,
        **overrides,
    }


def fetched_metadata(**overrides: Any) -> dict[str, Any]:
    return {
        "videoId": VIDEO,
        "channelId": CHANNEL,
        "durationSeconds": 10000,
        "publishedAt": "2026-11-20T18:00:00Z",
        "liveBroadcastContent": "none",
        **overrides,
    }


# -- metadata_fetch ----------------------------------------------------------------
def test_metadata_for_other_creator_marks_youtube_signals_unavailable(tmp_path: Path) -> None:
    repo = FakeRepo(projects={PROJECT: project()})
    google = FakeGoogle(
        {"www.googleapis.com/youtube/v3/videos": json_response(video_body(channel_id="UC_someone_else"))}
    )

    result = metadata_fetch(ctx_for(JobType.METADATA_FETCH, make_deps(repo, google), tmp_path))

    assert result == {
        "videoId": VIDEO,
        "title": "GTA 6 heist stream",
        "durationSeconds": 10000,
        "ownChannel": False,
    }
    saved = repo.projects[PROJECT]
    assert saved["youtube_metadata"]["channelTitle"] == "My Channel"
    assert saved["metadata_fetched_at"]
    assert saved["youtube_connection_id"] is None
    for signal in ("audience_retention", "replay_intensity"):
        row = repo.signal(signal)
        assert row["availability"] == "unavailable"
        assert row["reason"] == NOT_OWN_CHANNEL


def test_metadata_for_own_channel_links_connection(tmp_path: Path) -> None:
    repo = FakeRepo(
        projects={PROJECT: project()},
        connections={CONN: {"organization_id": ORG, "channel_id": CHANNEL, "status": "active"}},
    )
    google = FakeGoogle({"www.googleapis.com/youtube/v3/videos": json_response(video_body())})

    result = metadata_fetch(ctx_for(JobType.METADATA_FETCH, make_deps(repo, google), tmp_path))

    assert result["ownChannel"] is True
    assert repo.projects[PROJECT]["youtube_connection_id"] == CONN
    assert repo.signals == {}  # retention_fetch decides availability for own videos


def test_metadata_missing_video_fails_permanently(tmp_path: Path) -> None:
    repo = FakeRepo(projects={PROJECT: project()})
    google = FakeGoogle({"www.googleapis.com/youtube/v3/videos": json_response({"items": []})})
    with pytest.raises(PermanentJobError) as exc:
        metadata_fetch(ctx_for(JobType.METADATA_FETCH, make_deps(repo, google), tmp_path))
    assert exc.value.code == "youtube_video_unavailable"


def test_metadata_requires_api_key(tmp_path: Path) -> None:
    deps = Deps(settings=Settings(), repo=FakeRepo(projects={PROJECT: project()}))
    with pytest.raises(PermanentJobError) as exc:
        metadata_fetch(ctx_for(JobType.METADATA_FETCH, deps, tmp_path))
    assert exc.value.code == "not_configured"
    assert "YOUTUBE_API_KEY" in str(exc.value)


def test_payload_must_name_project(tmp_path: Path) -> None:
    deps = make_deps(FakeRepo(), FakeGoogle())
    with pytest.raises(PermanentJobError):
        metadata_fetch(ctx_for(JobType.METADATA_FETCH, deps, tmp_path, payload={}))


# -- retention_fetch ---------------------------------------------------------------
def own_channel_repo(deps_factory: Any = None) -> FakeRepo:
    return FakeRepo(
        projects={PROJECT: project(youtube_metadata=fetched_metadata(), youtube_connection_id=CONN)},
        connections={CONN: {"organization_id": ORG, "channel_id": CHANNEL, "status": "active"}},
    )


def connected_deps(repo: FakeRepo, google: FakeGoogle) -> Deps:
    deps = make_deps(repo, google)
    assert deps.cipher is not None
    repo.secrets[CONN] = deps.cipher.encrypt("refresh-1", CONN)
    return Deps(**{**deps.__dict__, "today": lambda: date(2026, 11, 28)})


def test_retention_fetch_stores_curve_and_spikes(tmp_path: Path) -> None:
    repo = own_channel_repo()
    google = FakeGoogle(
        {
            "oauth2.googleapis.com/token": json_response({"access_token": "fresh"}),
            "youtubeanalytics.googleapis.com/v2/reports": json_response(retention_body()),
        }
    )
    deps = connected_deps(repo, google)

    result = retention_fetch(ctx_for(JobType.RETENTION_FETCH, deps, tmp_path))

    assert result == {"points": 100, "spikes": 1, "available": True}
    assert google.form(0)["refresh_token"] == "refresh-1"  # decrypted with the row-bound key
    params = google.requests[1].url.params
    assert (params["startDate"], params["endDate"]) == ("2026-11-20", "2026-11-28")
    assert params["filters"] == f"video=={VIDEO};audienceType==ORGANIC"

    assert len(repo.retention) == 100
    first = repo.retention[(PROJECT, 0.01)]
    assert first["timestamp_seconds"] == pytest.approx(100)
    assert first["organization_id"] == ORG

    replay = repo.signal("replay_intensity")
    assert replay["availability"] == "available"
    spike = replay["summary"]["spikes"][0]
    assert 6000 <= spike["peakSeconds"] <= 6300
    assert repo.signal("audience_retention")["summary"]["points"] == 100
    assert repo.connections[CONN]["last_synced_at"]


def test_retention_with_no_data_yet_is_unavailable_not_failed(tmp_path: Path) -> None:
    repo = own_channel_repo()
    empty = {**retention_body(), "rows": []}
    google = FakeGoogle(
        {
            "oauth2.googleapis.com/token": json_response({"access_token": "fresh"}),
            "youtubeanalytics.googleapis.com/v2/reports": json_response(empty),
        }
    )
    result = retention_fetch(ctx_for(JobType.RETENTION_FETCH, connected_deps(repo, google), tmp_path))
    assert result == {"points": 0, "spikes": 0, "available": False}
    assert repo.signal("audience_retention")["reason"] == NO_DATA_YET
    assert repo.retention == {}


def test_retention_for_other_creator_is_refused(tmp_path: Path) -> None:
    repo = FakeRepo(projects={PROJECT: project(youtube_metadata=fetched_metadata())})
    google = FakeGoogle()
    with pytest.raises(PermanentJobError) as exc:
        retention_fetch(ctx_for(JobType.RETENTION_FETCH, make_deps(repo, google), tmp_path))
    assert exc.value.code == "not_own_channel"
    assert repo.signal("replay_intensity")["availability"] == "unavailable"
    assert google.requests == []  # no Google calls at all


def test_revoked_grant_marks_connection_revoked(tmp_path: Path) -> None:
    repo = own_channel_repo()
    google = FakeGoogle({"oauth2.googleapis.com/token": json_response({"error": "invalid_grant"}, 400)})
    with pytest.raises(ReauthRequiredError):
        retention_fetch(ctx_for(JobType.RETENTION_FETCH, connected_deps(repo, google), tmp_path))
    assert repo.connections[CONN]["status"] == "revoked"


def test_retention_requires_metadata_first(tmp_path: Path) -> None:
    repo = FakeRepo(projects={PROJECT: project(youtube_connection_id=CONN)})
    with pytest.raises(PermanentJobError) as exc:
        retention_fetch(ctx_for(JobType.RETENTION_FETCH, make_deps(repo, FakeGoogle()), tmp_path))
    assert exc.value.code == "metadata_missing"


def test_retention_refuses_live_streams(tmp_path: Path) -> None:
    repo = FakeRepo(
        projects={
            PROJECT: project(
                youtube_metadata=fetched_metadata(liveBroadcastContent="live", durationSeconds=0)
            )
        }
    )
    with pytest.raises(PermanentJobError) as exc:
        retention_fetch(ctx_for(JobType.RETENTION_FETCH, make_deps(repo, FakeGoogle()), tmp_path))
    assert exc.value.code == "video_not_ready"


def test_retention_with_inactive_connection_requires_reauth(tmp_path: Path) -> None:
    repo = own_channel_repo()
    repo.connections[CONN]["status"] = "revoked"
    with pytest.raises(ReauthRequiredError):
        retention_fetch(ctx_for(JobType.RETENTION_FETCH, connected_deps(repo, FakeGoogle()), tmp_path))


def test_retention_is_idempotent(tmp_path: Path) -> None:
    repo = own_channel_repo()
    google = FakeGoogle(
        {
            "oauth2.googleapis.com/token": json_response({"access_token": "fresh"}),
            "youtubeanalytics.googleapis.com/v2/reports": json_response(retention_body()),
        }
    )
    deps = connected_deps(repo, google)
    retention_fetch(ctx_for(JobType.RETENTION_FETCH, deps, tmp_path))
    retention_fetch(ctx_for(JobType.RETENTION_FETCH, deps, tmp_path))
    assert len(repo.retention) == 100
    assert len(repo.signals) == 2


# -- public_discovery --------------------------------------------------------------
def comments_body(items: list[tuple[str, str, int]], next_token: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "items": [
            {
                "snippet": {
                    "totalReplyCount": 1,
                    "topLevelComment": {
                        "snippet": {
                            "authorChannelId": {"value": author},
                            "textDisplay": text,
                            "likeCount": likes,
                        }
                    },
                }
            }
            for author, text, likes in items
        ]
    }
    if next_token:
        body["nextPageToken"] = next_token
    return body


DESCRIPTION = "Full stream\n\n0:00 Intro\n1:00 Police chase\n2:30:00 Outro"


def discovery_google(pages: list[dict[str, Any]], description: str = DESCRIPTION) -> FakeGoogle:
    video = video_body(channel_id="UC_someone_else")
    video["items"][0]["snippet"]["description"] = description
    responses = iter(pages)
    return FakeGoogle(
        {
            "www.googleapis.com/youtube/v3/videos": json_response(video),
            "www.googleapis.com/youtube/v3/commentThreads": lambda _r: httpx.Response(
                200, json=next(responses)
            ),
        }
    )


def test_public_discovery_ranks_moments_from_comments(tmp_path: Path) -> None:
    repo = FakeRepo(projects={PROJECT: project()})
    page1 = comments_body(
        [(f"u{i}", f"crash at 1:05 insane 😂 #{i}", 4) for i in range(8)] + [("z", "lovely video", 0)],
        next_token="p2",
    )
    page2 = comments_body(
        [(f"v{i}", f"the chase 12:45 lol {i}", 1) for i in range(3)] + [("solo", "wow 50:00", 99)]
    )
    google = discovery_google([page1, page2])

    ctx = ctx_for(JobType.PUBLIC_DISCOVERY, make_deps(repo, google), tmp_path)
    result = public_discovery(ctx)

    assert result["available"] is True
    assert result["comments"] == 13 and result["timestampMentions"] == 12
    assert result["chapters"] == 3 and result["candidates"] == 2  # "solo" has one commenter
    rows = repo.discovery[PROJECT]
    assert [r["discovery"]["peakSeconds"] for r in rows] == [65, 765]  # ranked by score
    top = rows[0]
    assert top["detector"] == "comment_timestamps"
    assert top["category"] == "car_crash"
    assert top["discovery"]["distinctAuthors"] == 8
    assert top["discovery"]["chapter"] == "Police chase"
    assert top["final_score"] > rows[1]["final_score"]
    assert top["organization_id"] == ORG and top["scoring_version"] == "discovery-v1"
    # No author identifiers are stored with the evidence.
    assert not any("u0" in s.split("#")[0] for s in top["evidence"])
    # Metadata was saved as a side effect because the project had none.
    assert repo.projects[PROJECT]["youtube_metadata"]["videoId"] == VIDEO


def test_public_discovery_is_idempotent(tmp_path: Path) -> None:
    repo = FakeRepo(projects={PROJECT: project()})
    pages = [comments_body([(f"u{i}", "at 1:05 wow", 0) for i in range(4)])]
    for _ in range(2):
        google = discovery_google(list(pages))
        public_discovery(ctx_for(JobType.PUBLIC_DISCOVERY, make_deps(repo, google), tmp_path))
    assert len(repo.discovery[PROJECT]) == 1


def test_public_discovery_with_comments_disabled_is_reported_not_failed(tmp_path: Path) -> None:
    repo = FakeRepo(projects={PROJECT: project()}, discovery={PROJECT: [{"stale": True}]})
    video = video_body()
    google = FakeGoogle(
        {
            "www.googleapis.com/youtube/v3/videos": json_response(video),
            "www.googleapis.com/youtube/v3/commentThreads": json_response(
                {"error": {"errors": [{"reason": "commentsDisabled"}]}}, 403
            ),
        }
    )
    result = public_discovery(ctx_for(JobType.PUBLIC_DISCOVERY, make_deps(repo, google), tmp_path))
    assert result == {"available": False, "reason": "comments_disabled", "comments": 0, "candidates": 0}
    assert repo.discovery[PROJECT] == []  # stale results cleared


def test_public_discovery_respects_the_page_cap(tmp_path: Path) -> None:
    repo = FakeRepo(projects={PROJECT: project()})
    endless = [comments_body([("a", "x", 0)], next_token="more") for _ in range(10)]
    google = discovery_google(endless)
    deps = make_deps(repo, google, DISCOVERY_MAX_COMMENT_PAGES=3)
    public_discovery(ctx_for(JobType.PUBLIC_DISCOVERY, deps, tmp_path))
    pages_requested = [r for r in google.requests if r.url.path.endswith("/commentThreads")]
    assert len(pages_requested) == 3


def test_public_discovery_refuses_live_streams(tmp_path: Path) -> None:
    repo = FakeRepo(projects={PROJECT: project()})
    google = FakeGoogle({"www.googleapis.com/youtube/v3/videos": json_response(video_body(live="live"))})
    with pytest.raises(PermanentJobError) as exc:
        public_discovery(ctx_for(JobType.PUBLIC_DISCOVERY, make_deps(repo, google), tmp_path))
    assert exc.value.code == "video_not_ready"
