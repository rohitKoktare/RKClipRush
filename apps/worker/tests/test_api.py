from __future__ import annotations

from collections.abc import Iterator

import fakeredis
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.main import create_app
from app.config import Settings

SECRET = "s" * 40
AUTH = {"Authorization": f"Bearer {SECRET}"}
JOB = "44444444-4444-4444-8444-444444444444"


@pytest.fixture
def client() -> Iterator[TestClient]:
    settings = Settings(WORKER_API_SECRET=SecretStr(SECRET), REDIS_KEY_PREFIX="apitest")
    app = create_app(settings, redis=fakeredis.FakeRedis())
    with TestClient(app) as c:
        yield c


def test_health_is_public(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_ready_reports_components(client: TestClient) -> None:
    res = client.get("/ready")
    body = res.json()
    assert body["redis"]["status"] == "ok"
    assert body["supabase"]["status"] == "unconfigured"
    assert body["queue"] == {"ready": 0, "processing": 0, "delayed": 0, "dead": 0}
    assert body["ffmpeg"]["status"] in {"ok", "missing"}


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong"}, {"Authorization": SECRET}, {"Authorization": f"Basic {SECRET}"}],
)
def test_jobs_require_bearer_secret(client: TestClient, headers: dict[str, str]) -> None:
    res = client.post(
        "/jobs", json={"jobId": JOB, "type": "diagnostic", "idempotencyKey": "k"}, headers=headers
    )
    assert res.status_code == 401


def test_enqueue_and_read_status(client: TestClient) -> None:
    res = client.post("/jobs", json={"jobId": JOB, "type": "diagnostic", "idempotencyKey": "k"}, headers=AUTH)
    assert res.status_code == 202
    assert res.json() == {"jobId": JOB, "duplicate": False}

    dup = client.post("/jobs", json={"jobId": JOB, "type": "diagnostic", "idempotencyKey": "k"}, headers=AUTH)
    assert dup.json()["duplicate"] is True

    status = client.get(f"/jobs/{JOB}", headers=AUTH)
    assert status.status_code == 200
    body = status.json()
    assert body["status"] == "queued"
    assert body["maxAttempts"] == 3
    assert body["jobId"] == JOB


def test_unimplemented_job_types_are_rejected(client: TestClient) -> None:
    res = client.post(
        "/jobs", json={"jobId": JOB, "type": "export_bundle", "idempotencyKey": "k"}, headers=AUTH
    )
    assert res.status_code == 501


def test_validation(client: TestClient) -> None:
    res = client.post(
        "/jobs", json={"jobId": "not-a-uuid", "type": "diagnostic", "idempotencyKey": "k"}, headers=AUTH
    )
    assert res.status_code == 422
    res = client.post(
        "/jobs", json={"jobId": JOB, "type": "diagnostic", "idempotencyKey": "k", "extra": 1}, headers=AUTH
    )
    assert res.status_code == 422


def test_unknown_job_is_404(client: TestClient) -> None:
    assert client.get(f"/jobs/{JOB}", headers=AUTH).status_code == 404


def test_app_refuses_to_start_without_secret() -> None:
    with pytest.raises(RuntimeError):
        create_app(Settings(WORKER_API_SECRET=None))


def test_short_secret_is_rejected() -> None:
    with pytest.raises(ValueError):
        Settings(WORKER_API_SECRET=SecretStr("short"))


# -- YouTube connection endpoints ------------------------------------------------
CONNECT_BODY = {
    "code": "auth-code",
    "codeVerifier": "v" * 43,
    "redirectUri": "http://localhost:3000/api/youtube/callback",
    "organizationId": "00000000-0000-4000-8000-0000000000aa",
    "userId": "00000000-0000-4000-8000-0000000000cc",
}


def youtube_client(google_routes: dict) -> TestClient:
    from .fakes import FakeGoogle, FakeRepo, make_deps

    settings = Settings(WORKER_API_SECRET=SecretStr(SECRET), REDIS_KEY_PREFIX="apitest")
    deps = make_deps(FakeRepo(), FakeGoogle(google_routes))
    return TestClient(create_app(settings, redis=fakeredis.FakeRedis(), deps=deps))


def test_connect_youtube_success() -> None:
    from .fakes import CHANNEL, json_response, token_body

    routes = {
        "oauth2.googleapis.com/token": json_response(token_body()),
        "openidconnect.googleapis.com/v1/userinfo": json_response({"sub": "s"}),
        "www.googleapis.com/youtube/v3/channels": json_response(
            {"items": [{"id": CHANNEL, "snippet": {"title": "Me"}}]}
        ),
    }
    with youtube_client(routes) as c:
        res = c.post("/youtube/connections", json=CONNECT_BODY, headers=AUTH)
    assert res.status_code == 200
    assert res.json()["channelId"] == CHANNEL
    assert res.json()["linkedProjects"] == 0


def test_connect_youtube_user_error_is_400() -> None:
    from .fakes import json_response, token_body

    with youtube_client({"oauth2.googleapis.com/token": json_response(token_body(refresh=None))}) as c:
        res = c.post("/youtube/connections", json=CONNECT_BODY, headers=AUTH)
    assert res.status_code == 400
    assert "long-lived" in res.json()["detail"]


def test_connect_youtube_bad_code_is_400() -> None:
    from .fakes import json_response

    with youtube_client(
        {"oauth2.googleapis.com/token": json_response({"error": "invalid_request"}, 400)}
    ) as c:
        res = c.post("/youtube/connections", json=CONNECT_BODY, headers=AUTH)
    assert res.status_code == 400


def test_connect_youtube_unconfigured_is_503(client: TestClient) -> None:
    res = client.post("/youtube/connections", json=CONNECT_BODY, headers=AUTH)
    assert res.status_code == 503
    assert "GOOGLE_OAUTH" in res.json()["detail"] or "SUPABASE" in res.json()["detail"]


def test_connect_youtube_requires_secret(client: TestClient) -> None:
    assert client.post("/youtube/connections", json=CONNECT_BODY).status_code == 401


def test_disconnect_unknown_connection_is_404() -> None:
    with youtube_client({}) as c:
        res = c.post(
            "/youtube/connections/00000000-0000-4000-8000-000000000999/disconnect",
            json={"organizationId": CONNECT_BODY["organizationId"]},
            headers=AUTH,
        )
    assert res.status_code == 404


def test_capabilities_report_the_script_writer(client: TestClient) -> None:
    assert client.get("/capabilities").status_code == 401
    res = client.get("/capabilities", headers=AUTH)
    assert res.status_code == 200
    assert res.json() == {
        "scriptWriter": {"available": False, "provider": None, "model": None, "paid": False}
    }
