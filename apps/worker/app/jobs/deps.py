"""External services available to job handlers and API endpoints.

Each service is optional: when its configuration is missing the `require_*`
accessor raises a PermanentJobError with a message that names the missing
environment variable, so a misconfigured job fails once with a clear reason.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from app.captions.transcribe import FasterWhisperTranscriber, Transcriber
from app.config import Settings
from app.jobs.errors import PermanentJobError
from app.media.cache import SourceCache
from app.media.ffmpeg import detect_media_tools
from app.media.voice import PiperSpeaker, Speaker
from app.script.writer import AnthropicWriter, OllamaWriter, ScriptWriter
from app.security.token_cipher import TokenCipher
from app.storage import Storage, SupabaseStorage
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
    storage: Storage | None = None
    source_cache: SourceCache | None = None
    transcriber: Transcriber | None = None
    speaker: Speaker | None = None
    script_writer: ScriptWriter | None = None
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

    def require_storage(self) -> Storage:
        if self.storage is None:
            raise _not_configured("Storage", "SUPABASE_URL / SUPABASE_SECRET_KEY")
        return self.storage

    def require_transcriber(self) -> Transcriber:
        if self.transcriber is None:
            raise _not_configured("Transcription", "faster-whisper")
        return self.transcriber

    def require_speaker(self) -> Speaker:
        if self.speaker is None:
            raise _not_configured("Voiceover", "piper-tts")
        return self.speaker

    def require_script_writer(self) -> ScriptWriter:
        if self.script_writer is None:
            raise _not_configured(
                "AI scripts", "SCRIPT_PROVIDER=anthropic with ANTHROPIC_API_KEY, or SCRIPT_PROVIDER=ollama"
            )
        return self.script_writer

    def require_ffmpeg(self) -> tuple[str, str]:
        """Paths of ffmpeg and ffprobe, or a clear error if either is missing."""
        tools = detect_media_tools(self.settings.ffmpeg_path, self.settings.ffprobe_path)
        missing = [name for name, tool in tools.items() if not tool.available]
        if missing:
            raise PermanentJobError(
                f"{' and '.join(missing)} not found on the worker. "
                "Install FFmpeg or set FFMPEG_PATH / FFPROBE_PATH.",
                code="ffmpeg_missing",
            )
        return str(tools["ffmpeg"].path), str(tools["ffprobe"].path)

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
    storage = (
        SupabaseStorage(settings.supabase_url, settings.supabase_secret_key.get_secret_value())
        if settings.supabase_url and settings.supabase_secret_key
        else None
    )
    return Deps(
        settings=settings,
        repo=repo,
        youtube=youtube,
        oauth=oauth,
        analytics=analytics,
        cipher=cipher,
        storage=storage,
        source_cache=SourceCache(settings.source_cache_dir, int(settings.source_cache_max_gb * 1024**3)),
        transcriber=FasterWhisperTranscriber(settings.whisper_model),
        speaker=PiperSpeaker(settings.voices_dir),
        script_writer=build_script_writer(settings),
    )


def build_script_writer(settings: Settings) -> ScriptWriter | None:
    """The configured script provider, or None when the feature is off or missing its key."""
    if settings.script_provider == "anthropic" and settings.anthropic_api_key:
        return AnthropicWriter(
            settings.anthropic_api_key.get_secret_value(), settings.script_model, settings.script_effort
        )
    if settings.script_provider == "ollama":
        return OllamaWriter(settings.ollama_url, settings.ollama_model)
    return None
