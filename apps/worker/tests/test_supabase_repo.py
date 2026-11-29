from __future__ import annotations

import httpx
import pytest

from app.jobs.errors import PermanentJobError, RetryableJobError
from app.supabase_repo import SupabaseRepository, bytea_to_hex, hex_to_bytes

from .fakes import decode_json


def repo_with(handler) -> tuple[SupabaseRepository, list[httpx.Request]]:  # type: ignore[no-untyped-def]
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    client = httpx.Client(transport=httpx.MockTransport(record))
    return SupabaseRepository("https://x.supabase.co/", "sb_secret_abc", client=client), seen


def test_bytea_round_trip() -> None:
    assert bytea_to_hex(b"\x01\xff") == "\\x01ff"
    assert hex_to_bytes("\\x01ff") == b"\x01\xff"


def test_upsert_signals_uses_conflict_target() -> None:
    repo, seen = repo_with(lambda _r: httpx.Response(201))
    repo.upsert_video_signals([{"project_id": "p", "signal_type": "audio_excitement", "provider": "x"}])
    request = seen[0]
    assert request.method == "POST"
    assert request.url.path == "/rest/v1/video_signals"
    assert request.url.params["on_conflict"] == "project_id,signal_type,provider"
    assert "merge-duplicates" in request.headers["Prefer"]
    assert request.headers["apikey"] == "sb_secret_abc"
    assert decode_json(request)[0]["provider"] == "x"


def test_empty_upserts_skip_the_network() -> None:
    repo, seen = repo_with(lambda _r: httpx.Response(201))
    repo.upsert_retention_points([])
    repo.upsert_video_signals([])
    assert seen == []


def test_secret_is_sent_as_hex_bytea_and_read_back() -> None:
    repo, seen = repo_with(
        lambda r: (
            httpx.Response(200, json=[{"encrypted_refresh_token": "\\x0102"}])
            if r.method == "GET"
            else httpx.Response(201)
        )
    )
    repo.upsert_connection_secret("c1", b"\x01\x02")
    assert decode_json(seen[0])["encrypted_refresh_token"] == "\\x0102"
    assert repo.get_refresh_token_ciphertext("c1") == b"\x01\x02"
    assert seen[1].url.params["connection_id"] == "eq.c1"


def test_link_projects_filters_by_channel_json_path() -> None:
    repo, seen = repo_with(lambda _r: httpx.Response(200, json=[{"id": "p1"}, {"id": "p2"}]))
    assert repo.link_projects_to_connection("org", "UC1", "conn") == 2
    params = seen[0].url.params
    assert params["organization_id"] == "eq.org"
    assert params["youtube_metadata->>channelId"] == "eq.UC1"


@pytest.mark.parametrize(
    ("status", "error"), [(500, RetryableJobError), (503, RetryableJobError), (400, PermanentJobError)]
)
def test_error_mapping(status: int, error: type[Exception]) -> None:
    repo, _ = repo_with(lambda _r: httpx.Response(status, text="nope"))
    with pytest.raises(error):
        repo.get_project("p")


def test_network_errors_are_retryable() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    repo, _ = repo_with(boom)
    with pytest.raises(RetryableJobError):
        repo.get_project("p")


def test_render_reads_every_column_it_needs() -> None:
    """The render uses these columns; a missing one silently drops a feature (it happened once with audio)."""
    repo, seen = repo_with(lambda _r: httpx.Response(200, json=[]))
    repo.get_clip("c1")
    repo.get_source_video("s1")
    repo.get_audio_track("t1")
    clip_cols, source_cols, track_cols = (set(r.url.params["select"].split(",")) for r in seen)
    assert {"audio", "caption_style", "crop", "caption_template_id", "start_seconds"} <= clip_cols
    assert {"audio_codec", "size_bytes", "width", "height", "fps", "duration_seconds"} <= source_cols
    assert {"organization_id", "storage_bucket", "storage_path", "duration_seconds"} <= track_cols
    assert seen[2].url.path == "/rest/v1/audio_tracks"


def test_replace_media_candidates_links_scores_to_the_new_rows() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("highlight_candidates"):
            return httpx.Response(201, json=[{"id": "c1"}, {"id": "c2"}])
        return httpx.Response(204)

    repo, seen = repo_with(handler)
    items = [
        ({"project_id": "p", "title": "a"}, [{"signal_type": "audio_excitement", "score": 0.9}]),
        ({"project_id": "p", "title": "b"}, [{"signal_type": "audio_excitement", "score": 0.8}]),
    ]
    repo.replace_media_candidates("p", items)
    delete, insert, scores = seen
    assert delete.method == "DELETE" and delete.url.params["detector"] == "eq.media_signals"
    assert delete.url.params["project_id"] == "eq.p"
    assert "return=representation" in insert.headers["Prefer"]
    assert [s["candidate_id"] for s in decode_json(scores)] == ["c1", "c2"]
    assert scores.url.path == "/rest/v1/highlight_scores"


def test_replace_media_candidates_with_nothing_only_clears() -> None:
    repo, seen = repo_with(lambda _r: httpx.Response(204))
    repo.replace_media_candidates("p", [])
    assert [r.method for r in seen] == ["DELETE"]


def test_export_clips_are_read_through_the_items_in_order() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json=[{"clips": {"id": "c1", "title": "a"}}, {"clips": None}, {"clips": {"id": "c2"}}]
        )

    repo, seen = repo_with(handler)
    assert [c["id"] for c in repo.list_export_clips("e1")] == ["c1", "c2"]
    params = seen[0].url.params
    assert seen[0].url.path == "/rest/v1/export_items" and params["export_id"] == "eq.e1"
    assert (
        "clips(" in params["select"]
        and "storage_path" in params["select"]
        and params["order"].startswith("created_at")
    )
