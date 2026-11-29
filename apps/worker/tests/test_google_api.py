from __future__ import annotations

import pytest

from app.jobs.errors import PermanentJobError, RetryableJobError
from app.youtube.google_api import (
    GoogleOAuthClient,
    ReauthRequiredError,
    YouTubeAnalyticsClient,
    YouTubeDataClient,
    parse_iso8601_duration,
)

from .fakes import VIDEO, FakeGoogle, json_response, video_body


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("PT0S", 0),
        ("P0D", 0),
        ("PT45S", 45),
        ("PT4M13S", 253),
        ("PT2H46M40S", 10000),
        ("P1DT2H", 93600),
        ("PT1.5S", 1.5),
    ],
)
def test_parse_duration(value: str, seconds: float) -> None:
    assert parse_iso8601_duration(value) == seconds


@pytest.mark.parametrize("value", ["", "P", "PT", "4M", "PT4X", "P1W"])
def test_parse_duration_rejects(value: str) -> None:
    with pytest.raises(ValueError):
        parse_iso8601_duration(value)


def test_get_video_parses_metadata() -> None:
    google = FakeGoogle({"www.googleapis.com/youtube/v3/videos": json_response(video_body())})
    meta = YouTubeDataClient("key", client=google.client()).get_video(VIDEO)

    assert meta is not None
    assert meta.duration_seconds == 10000
    assert meta.thumbnail_url == "https://i.ytimg.com/h.jpg"  # best available size
    assert meta.to_summary()["channelId"] == "UC_own_channel_000000000"
    params = google.requests[0].url.params
    assert params["id"] == VIDEO and params["part"] == "snippet,contentDetails" and params["key"] == "key"


def test_get_video_returns_none_when_missing() -> None:
    google = FakeGoogle({"www.googleapis.com/youtube/v3/videos": json_response({"items": []})})
    assert YouTubeDataClient("key", client=google.client()).get_video(VIDEO) is None


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (403, {"error": {"errors": [{"reason": "quotaExceeded"}]}}, RetryableJobError),
        (429, {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}, RetryableJobError),
        (503, {"error": {"message": "backend"}}, RetryableJobError),
        (400, {"error": {"errors": [{"reason": "keyInvalid"}]}}, PermanentJobError),
        (403, {"error": {"errors": [{"reason": "forbidden"}]}}, PermanentJobError),
    ],
)
def test_error_classification(status: int, body: dict, error: type[Exception]) -> None:
    google = FakeGoogle({"www.googleapis.com/youtube/v3/videos": json_response(body, status)})
    with pytest.raises(error):
        YouTubeDataClient("key", client=google.client()).get_video(VIDEO)


def test_revoked_refresh_token_requires_reauth() -> None:
    google = FakeGoogle({"oauth2.googleapis.com/token": json_response({"error": "invalid_grant"}, 400)})
    with pytest.raises(ReauthRequiredError):
        GoogleOAuthClient("id", "secret", client=google.client()).refresh_access_token("r")


def test_code_exchange_sends_pkce_verifier() -> None:
    google = FakeGoogle(
        {
            "oauth2.googleapis.com/token": json_response(
                {"access_token": "a", "refresh_token": "r", "scope": "x y"}
            )
        }
    )
    tokens = GoogleOAuthClient("id", "secret", client=google.client()).exchange_code(
        "code", "v" * 43, "https://app/cb"
    )
    form = google.form(0)
    assert form["grant_type"] == "authorization_code"
    assert form["code_verifier"] == "v" * 43
    assert form["redirect_uri"] == "https://app/cb"
    assert tokens.scopes == ("x", "y")


def test_retention_report_request() -> None:
    google = FakeGoogle({"youtubeanalytics.googleapis.com/v2/reports": json_response({"rows": []})})
    YouTubeAnalyticsClient(client=google.client()).retention_report(
        "tok", VIDEO, "2026-11-20", "2026-11-28", "ORGANIC"
    )
    request = google.requests[0]
    assert request.headers["Authorization"] == "Bearer tok"
    params = request.url.params
    assert params["ids"] == "channel==MINE"
    assert params["dimensions"] == "elapsedVideoTimeRatio"
    assert params["metrics"] == "audienceWatchRatio,relativeRetentionPerformance"
    assert params["filters"] == f"video=={VIDEO};audienceType==ORGANIC"
    assert (params["startDate"], params["endDate"]) == ("2026-11-20", "2026-11-28")
