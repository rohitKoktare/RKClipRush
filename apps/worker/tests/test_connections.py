from __future__ import annotations

import pytest

from app.youtube.connections import ConnectError, connect_channel, disconnect_channel
from app.youtube.google_api import SCOPE_YOUTUBE_READONLY

from .fakes import (
    CHANNEL,
    ORG,
    OTHER_ORG,
    PROJECT,
    USER,
    FakeGoogle,
    FakeRepo,
    json_response,
    make_deps,
    token_body,
)

VERIFIER = "v" * 43


def google_for(token: dict, channel_items: list | None = None) -> FakeGoogle:
    items = [{"id": CHANNEL, "snippet": {"title": "My Channel"}}] if channel_items is None else channel_items
    return FakeGoogle(
        {
            "oauth2.googleapis.com/token": json_response(token),
            "oauth2.googleapis.com/revoke": json_response({}),
            "openidconnect.googleapis.com/v1/userinfo": json_response({"sub": "google-sub-1"}),
            "www.googleapis.com/youtube/v3/channels": json_response({"items": items}),
        }
    )


def connect(deps):  # type: ignore[no-untyped-def]
    return connect_channel(
        deps,
        code="c",
        code_verifier=VERIFIER,
        redirect_uri="https://app/cb",
        organization_id=ORG,
        user_id=USER,
    )


def test_connect_stores_encrypted_token_and_links_projects() -> None:
    repo = FakeRepo(
        projects={
            PROJECT: {"id": PROJECT, "organization_id": ORG, "youtube_metadata": {"channelId": CHANNEL}}
        }
    )
    deps = make_deps(repo, google_for(token_body()))

    result = connect(deps)

    assert (result.channel_id, result.channel_title, result.linked_projects) == (CHANNEL, "My Channel", 1)
    conn = repo.connections[result.connection_id]
    assert conn["google_subject"] == "google-sub-1"
    assert conn["status"] == "active"
    blob = repo.secrets[result.connection_id]
    assert b"refresh-1" not in blob
    assert deps.cipher is not None and deps.cipher.decrypt(blob, result.connection_id) == "refresh-1"
    assert repo.projects[PROJECT]["youtube_connection_id"] == result.connection_id


def test_reconnecting_updates_the_same_connection() -> None:
    repo = FakeRepo()
    first = connect(make_deps(repo, google_for(token_body())))
    second = connect(make_deps(repo, google_for(token_body(refresh="refresh-2"))))
    assert first.connection_id == second.connection_id
    assert len(repo.connections) == 1


def test_missing_analytics_scope_is_rejected_and_revoked() -> None:
    google = google_for(token_body(scopes=(SCOPE_YOUTUBE_READONLY,)))
    repo = FakeRepo()
    with pytest.raises(ConnectError, match="Analytics"):
        connect(make_deps(repo, google))
    assert "oauth2.googleapis.com/revoke" in google.paths()
    assert repo.connections == {}


def test_missing_refresh_token_is_rejected() -> None:
    with pytest.raises(ConnectError, match="long-lived"):
        connect(make_deps(FakeRepo(), google_for(token_body(refresh=None))))


def test_account_without_channel_is_rejected() -> None:
    with pytest.raises(ConnectError, match="no YouTube channel"):
        connect(make_deps(FakeRepo(), google_for(token_body(), channel_items=[])))


def test_disconnect_revokes_and_deletes_token() -> None:
    repo = FakeRepo(
        projects={
            PROJECT: {"id": PROJECT, "organization_id": ORG, "youtube_metadata": {"channelId": CHANNEL}}
        }
    )
    google = google_for(token_body())
    deps = make_deps(repo, google)
    conn = connect(deps)

    assert disconnect_channel(deps, connection_id=conn.connection_id, organization_id=ORG) is True
    assert conn.connection_id not in repo.secrets
    assert repo.connections[conn.connection_id]["status"] == "revoked"
    assert repo.projects[PROJECT]["youtube_connection_id"] is None
    revoke = [r for r in google.requests if r.url.path == "/revoke"][-1]
    assert b"refresh-1" in revoke.content


def test_disconnect_refuses_other_organizations() -> None:
    repo = FakeRepo()
    deps = make_deps(repo, google_for(token_body()))
    conn = connect(deps)
    assert disconnect_channel(deps, connection_id=conn.connection_id, organization_id=OTHER_ORG) is False
    assert conn.connection_id in repo.secrets
