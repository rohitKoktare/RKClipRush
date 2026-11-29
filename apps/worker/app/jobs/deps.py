"""External services available to job handlers and API endpoints.

Each service is optional: when its configuration is missing the `require_*`
accessor raises a PermanentJobError with a message that names the missing
environment variable, so a misconfigured job fails once with a clear reason.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from app.config import Settings
from app.jobs.errors import PermanentJobError
from app.security.token_cipher import TokenCipher
from app.supabase_repo import Repository, SupabaseRepository
from app.youtube.google_api import GoogleOAuthClient, YouTubeAnalyticsClient, YouTubeDataClient


def _utc_today() -> date:
    return datetime.now(UTC).date()


def _not_configured(what: str, env: str) -> PermanentJobError:
    return PermanentJobError(f"{what} is not configured on the worker ({env}).", code="not_configured")


@dataclass(frozen=True)
class Deps:
    settings: Settings
    repo: Repository | None = None
    youtube: YouTubeDataClient | None = None
    oauth: GoogleOAuthClient | None = None
    analytics: YouTubeAnalyticsClient | None = None
    cipher: TokenCipher | None = None
    today: Callable[[], date] = field(default=_utc_today)

    def require_repo(self) -> Repository:
        if self.repo is None:
            raise _not_configured("Supabase", "SUPABASE_URL / SUPABASE_SECRET_KEY")
        return self.repo

    def require_youtube(self) -> YouTubeDataClient:
        if self.youtube is None:
            raise _not_configured("The YouTube Data API", "YOUTUBE_API_KEY")
        return self.youtube

    def require_oauth(self) -> tuple[GoogleOAuthClient, TokenCipher]:
        if self.oauth is None or self.cipher is None:
            raise _not_configured(
                "Google OAuth", "GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET / TOKEN_ENCRYPTION_KEY"
            )
        return self.oauth, self.cipher

    def require_analytics(self) -> YouTubeAnalyticsClient:
        if self.analytics is None:
            raise _not_configured("The YouTube Analytics API", "GOOGLE_OAUTH_*")
        return self.analytics


def build_deps(settings: Settings) -> Deps:
    repo = (
        SupabaseRepository(settings.supabase_url, settings.supabase_secret_key.get_secret_value())
        if settings.supabase_url and settings.supabase_secret_key
        else None
    )
    youtube = (
        YouTubeDataClient(settings.youtube_api_key.get_secret_value()) if settings.youtube_api_key else None
    )
    oauth = analytics = cipher = None
    if (
        settings.google_oauth_client_id
        and settings.google_oauth_client_secret
        and settings.token_encryption_key
    ):
        oauth = GoogleOAuthClient(
            settings.google_oauth_client_id, settings.google_oauth_client_secret.get_secret_value()
        )
        analytics = YouTubeAnalyticsClient()
        cipher = TokenCipher(settings.token_encryption_key.get_secret_value())
    return Deps(
        settings=settings, repo=repo, youtube=youtube, oauth=oauth, analytics=analytics, cipher=cipher
    )
