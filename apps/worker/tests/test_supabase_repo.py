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
