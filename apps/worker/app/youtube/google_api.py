"""Thin clients for the official Google APIs we use. No SDK: a few REST calls over httpx.

  * YouTube Data API v3      videos.list (metadata), channels.list?mine=true
  * Google OAuth 2.0         code exchange (with PKCE), refresh, revoke, userinfo
  * YouTube Analytics API v2 reports.query (audience retention, own channel only)

Error classification:
  network / 5xx / 429 / quota & rate-limit reasons -> RetryableJobError
  invalid_grant (revoked or expired refresh token)  -> ReauthRequiredError
  anything else                                     -> PermanentJobError
"""

from __future__ import annotations

import re
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, cast

import httpx

from app.jobs.errors import PermanentJobError, RetryableJobError

DATA_API = "https://www.googleapis.com/youtube/v3"
ANALYTICS_API = "https://youtubeanalytics.googleapis.com/v2/reports"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - endpoint URL, not a secret
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"

SCOPE_YOUTUBE_READONLY = "https://www.googleapis.com/auth/youtube.readonly"
SCOPE_ANALYTICS_READONLY = "https://www.googleapis.com/auth/yt-analytics.readonly"

RETRYABLE_REASONS = {"quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded", "backendError"}
# Permanent, but meaningful to the user: reported with their own error code.
SPECIFIC_CODES = {"commentsDisabled": "comments_disabled", "videoNotFound": "youtube_video_unavailable"}


class ReauthRequiredError(PermanentJobError):
    """The user must reconnect their channel (refresh token revoked or expired)."""

    code = "youtube_reauth_required"


def _reason(body: Any) -> str | None:
    try:
        errors = body["error"]["errors"]
        return cast(str, errors[0]["reason"])
    except (KeyError, IndexError, TypeError):
        return None


def _raise_for(res: httpx.Response, what: str) -> None:
    if res.status_code < 400:
        return
    try:
        body: Any = res.json()
    except ValueError:
        body = None
    reason = _reason(body)
    if isinstance(body, dict) and body.get("error") == "invalid_grant":
        raise ReauthRequiredError(f"{what}: Google rejected the stored authorisation. Reconnect the channel.")
    if res.status_code >= 500 or res.status_code == 429 or reason in RETRYABLE_REASONS:
        raise RetryableJobError(
            f"{what}: Google API {res.status_code} ({reason or 'error'})", code="google_api_retry"
        )
    if reason in SPECIFIC_CODES:
        raise PermanentJobError(f"{what}: {reason}", code=SPECIFIC_CODES[reason])
    message = (
        body.get("error", {}).get("message")
        if isinstance(body, dict) and isinstance(body.get("error"), dict)
        else None
    )
    raise PermanentJobError(
        f"{what}: Google API {res.status_code} ({reason or message or 'error'})", code="google_api_error"
    )


def _send(client: httpx.Client, what: str, method: str, url: str, **kwargs: Any) -> Any:
    try:
        res = client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise RetryableJobError(f"{what}: network error {exc}", code="google_api_retry") from exc
    _raise_for(res, what)
    return res.json() if res.content else None


# -- ISO 8601 durations ("PT4H2M10S", "P1DT2H") --------------------------------------
_DURATION = re.compile(r"^P(?:(?P<d>\d+)D)?(?:T(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:(?P<s>\d+(?:\.\d+)?)S)?)?$")


def parse_iso8601_duration(value: str) -> float:
    match = _DURATION.match(value)
    if not match or value in ("P", "PT"):
        raise ValueError(f"invalid ISO 8601 duration: {value!r}")
    parts = {k: float(v) if v else 0.0 for k, v in match.groupdict().items()}
    return parts["d"] * 86400 + parts["h"] * 3600 + parts["m"] * 60 + parts["s"]


# -- Data API -------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class VideoMetadata:
    video_id: str
    title: str
    channel_id: str
    channel_title: str
    published_at: str
    duration_seconds: float
    live_broadcast_content: str
    thumbnail_url: str | None
    description: str = ""

    def to_summary(self) -> dict[str, Any]:
        """Shape stored in projects.youtube_metadata (matches YouTubeVideoSummary in shared-types)."""
        return {
            "videoId": self.video_id,
            "title": self.title,
            "channelId": self.channel_id,
            "channelTitle": self.channel_title,
            "publishedAt": self.published_at,
            "durationSeconds": self.duration_seconds,
            "liveBroadcastContent": self.live_broadcast_content,
            "thumbnailUrl": self.thumbnail_url,
        }


@dataclass(frozen=True, slots=True)
class PublicComment:
    author: str
    text: str
    likes: int
    replies: int


class YouTubeDataClient:
    def __init__(self, api_key: str, client: httpx.Client | None = None) -> None:
        self._key = api_key
        self._client = client or httpx.Client(timeout=15.0)

    def get_video(self, video_id: str) -> VideoMetadata | None:
        """videos.list costs 1 quota unit. Returns None if the video is missing or private."""
        body = _send(
            self._client,
            "Fetch video metadata",
            "GET",
            f"{DATA_API}/videos",
            params={"part": "snippet,contentDetails", "id": video_id, "key": self._key},
        )
        items = body.get("items") or []
        if not items:
            return None
        item = items[0]
        snippet, details = item["snippet"], item.get("contentDetails", {})
        thumbs = snippet.get("thumbnails") or {}
        best = next(
            (thumbs[k]["url"] for k in ("maxres", "standard", "high", "medium", "default") if k in thumbs),
            None,
        )
        return VideoMetadata(
            video_id=item["id"],
            title=snippet.get("title", ""),
            channel_id=snippet.get("channelId", ""),
            channel_title=snippet.get("channelTitle", ""),
            published_at=snippet.get("publishedAt", ""),
            duration_seconds=parse_iso8601_duration(details.get("duration", "P0D")),
            live_broadcast_content=snippet.get("liveBroadcastContent", "none"),
            thumbnail_url=best,
            description=snippet.get("description", ""),
        )

    def list_comment_threads(
        self, video_id: str, page_token: str | None = None, order: str = "relevance"
    ) -> tuple[list[PublicComment], str | None]:
        """commentThreads.list: 1 quota unit per page of up to 100 top-level comments.

        Raises PermanentJobError(code="comments_disabled") when comments are off.
        """
        params = {
            "part": "snippet",
            "videoId": video_id,
            "maxResults": "100",
            "order": order,
            "textFormat": "plainText",
            "key": self._key,
        }
        if page_token:
            params["pageToken"] = page_token
        body = _send(self._client, "Fetch comments", "GET", f"{DATA_API}/commentThreads", params=params)
        comments: list[PublicComment] = []
        for item in body.get("items") or []:
            top = item.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
            author = top.get("authorChannelId", {}).get("value") or top.get("authorDisplayName") or ""
            comments.append(
                PublicComment(
                    author=str(author),
                    text=str(top.get("textDisplay", "")),
                    likes=int(top.get("likeCount", 0) or 0),
                    replies=int(item.get("snippet", {}).get("totalReplyCount", 0) or 0),
                )
            )
        return comments, body.get("nextPageToken")


# -- OAuth ----------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class TokenSet:
    access_token: str
    refresh_token: str | None
    expires_in: int
    scopes: tuple[str, ...]


class GoogleOAuthClient:
    def __init__(self, client_id: str, client_secret: str, client: httpx.Client | None = None) -> None:
        self._id = client_id
        self._secret = client_secret
        self._client = client or httpx.Client(timeout=15.0)

    def exchange_code(self, code: str, code_verifier: str, redirect_uri: str) -> TokenSet:
        body = _send(
            self._client,
            "Exchange authorisation code",
            "POST",
            TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": redirect_uri,
                "client_id": self._id,
                "client_secret": self._secret,
            },
        )
        return TokenSet(
            access_token=body["access_token"],
            refresh_token=body.get("refresh_token"),
            expires_in=int(body.get("expires_in", 0)),
            scopes=tuple(str(body.get("scope", "")).split()),
        )

    def refresh_access_token(self, refresh_token: str) -> str:
        body = _send(
            self._client,
            "Refresh access token",
            "POST",
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": self._id,
                "client_secret": self._secret,
            },
        )
        return cast(str, body["access_token"])

    def revoke(self, token: str) -> None:
        """Best effort: an already-revoked token returns 400, which is fine."""
        with suppress(httpx.HTTPError):
            self._client.post(REVOKE_URL, data={"token": token})

    def google_subject(self, access_token: str) -> str:
        body = _send(
            self._client,
            "Read Google account",
            "GET",
            USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        return cast(str, body["sub"])

    def my_channel(self, access_token: str) -> tuple[str, str] | None:
        """channels.list?mine=true (1 quota unit). Returns (channel_id, title) or None."""
        body = _send(
            self._client,
            "Read YouTube channel",
            "GET",
            f"{DATA_API}/channels",
            params={"part": "snippet", "mine": "true"},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        items = body.get("items") or []
        if not items:
            return None
        return items[0]["id"], items[0]["snippet"].get("title", "")


# -- Analytics API ---------------------------------------------------------------------
class YouTubeAnalyticsClient:
    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(timeout=30.0)

    def retention_report(
        self, access_token: str, video_id: str, start_date: str, end_date: str, audience_type: str
    ) -> dict[str, Any]:
        """Audience retention for one video on the authorised channel (~100 points)."""
        return cast(
            dict[str, Any],
            _send(
                self._client,
                "Fetch audience retention",
                "GET",
                ANALYTICS_API,
                params={
                    "ids": "channel==MINE",
                    "startDate": start_date,
                    "endDate": end_date,
                    "metrics": "audienceWatchRatio,relativeRetentionPerformance",
                    "dimensions": "elapsedVideoTimeRatio",
                    "filters": f"video=={video_id};audienceType=={audience_type}",
                },
                headers={"Authorization": f"Bearer {access_token}"},
            ),
        )
