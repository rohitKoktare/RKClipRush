"""Worker configuration, loaded from environment variables (and an optional .env file)."""

from __future__ import annotations

import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    redis_key_prefix: str = Field(default="cliprush", alias="REDIS_KEY_PREFIX")

    # Shared secret the web app sends as "Authorization: Bearer <secret>".
    # Optional so the consumer can run without the API; the API refuses to
    # start without it.
    worker_api_secret: SecretStr | None = Field(default=None, alias="WORKER_API_SECRET")

    # Supabase service access for writing job status. Both or neither.
    supabase_url: str | None = Field(default=None, alias="SUPABASE_URL")
    supabase_secret_key: SecretStr | None = Field(default=None, alias="SUPABASE_SECRET_KEY")

    # YouTube Data API v3 key (public metadata). Free quota: 10,000 units/day.
    youtube_api_key: SecretStr | None = Field(default=None, alias="YOUTUBE_API_KEY")

    # Google OAuth web client (YouTube channel connection). The secret stays here,
    # never in the web app.
    google_oauth_client_id: str | None = Field(default=None, alias="GOOGLE_OAUTH_CLIENT_ID")
    google_oauth_client_secret: SecretStr | None = Field(default=None, alias="GOOGLE_OAUTH_CLIENT_SECRET")

    # base64-encoded 32-byte key for AES-256-GCM encryption of OAuth refresh tokens.
    token_encryption_key: SecretStr | None = Field(default=None, alias="TOKEN_ENCRYPTION_KEY")

    # Audience type for retention reports: ORGANIC excludes ad traffic, which distorts retention.
    retention_audience_type: str = Field(default="ORGANIC", alias="RETENTION_AUDIENCE_TYPE")

    # Media tools. Leave unset to find ffmpeg/ffprobe on PATH.
    ffmpeg_path: str | None = Field(default=None, alias="FFMPEG_PATH")
    ffprobe_path: str | None = Field(default=None, alias="FFPROBE_PATH")
    # Folder with the caption fonts (TTF/OTF) libass should use. The Docker image installs Inter.
    caption_fonts_dir: str | None = Field(default=None, alias="CAPTION_FONTS_DIR")
    # faster-whisper model: tiny / base / small / medium. Bigger = more accurate, slower on CPU.
    whisper_model: str = Field(default="base", alias="WHISPER_MODEL")
    whisper_language: str | None = Field(default=None, alias="WHISPER_LANGUAGE")
    # Render quality. x264 preset: slower = smaller file at the same quality, but longer renders.
    # Measured on a real clip: sharpness comes from the scaling/sharpening filters, not the preset.
    # CRF: lower = higher quality and bigger files (17 is visually near-lossless for most video).
    render_preset: Literal[
        "ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower"
    ] = Field(default="veryfast", alias="RENDER_PRESET")
    render_crf: int = Field(default=17, ge=12, le=28, alias="RENDER_CRF")

    # AI voiceover scripts (optional). "anthropic" is paid per use (ANTHROPIC_API_KEY);
    # "ollama" is a free local model (OLLAMA_URL / OLLAMA_MODEL); "none" turns the feature off.
    script_provider: Literal["none", "anthropic", "ollama"] = Field(default="none", alias="SCRIPT_PROVIDER")
    anthropic_api_key: SecretStr | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    script_model: str = Field(default="claude-opus-5-5", alias="SCRIPT_MODEL")
    script_effort: Literal["low", "medium", "high"] = Field(default="low", alias="SCRIPT_EFFORT")
    ollama_url: str = Field(default="http://127.0.0.1:11434", alias="OLLAMA_URL")
    ollama_model: str = Field(default="llama3.2", alias="OLLAMA_MODEL")
    # Scripts each workspace may generate per day (a cost guard for the paid provider).
    script_daily_limit: int = Field(default=50, ge=0, le=10000, alias="SCRIPT_DAILY_LIMIT")

    # Local cache of source videos (fetched once, reused by every short). Evicts oldest when full.
    source_cache_dir: Path = Field(
        default=Path(tempfile.gettempdir()) / "cliprush-sources", alias="SOURCE_CACHE_DIR"
    )
    source_cache_max_gb: float = Field(default=30.0, gt=0, alias="SOURCE_CACHE_MAX_GB")
    # Piper voice models for voiceovers (~60 MB each), downloaded on first use.
    voices_dir: Path = Field(default=Path(tempfile.gettempdir()) / "cliprush-voices", alias="VOICES_DIR")

    # Public Video Discovery: comment pages to read (100 comments and 1 quota unit each)
    # and the window within which timestamps count as the same moment.
    discovery_max_comment_pages: int = Field(default=10, ge=1, le=50, alias="DISCOVERY_MAX_COMMENT_PAGES")
    discovery_window_seconds: int = Field(default=30, ge=5, le=120, alias="DISCOVERY_WINDOW_SECONDS")

    # How often the runner re-enqueues processing_jobs rows stuck in "queued" (outbox recovery).
    reconcile_interval_seconds: int = Field(default=30, ge=5, alias="WORKER_RECONCILE_INTERVAL_SECONDS")

    temp_dir: Path = Field(default=Path(tempfile.gettempdir()) / "cliprush", alias="WORKER_TEMP_DIR")
    temp_max_age_hours: float = Field(default=6.0, gt=0, alias="WORKER_TEMP_MAX_AGE_HOURS")

    lease_seconds: int = Field(default=300, ge=10, alias="WORKER_LEASE_SECONDS")
    retry_base_seconds: float = Field(default=10.0, gt=0, alias="WORKER_RETRY_BASE_SECONDS")
    retry_max_seconds: float = Field(default=600.0, gt=0, alias="WORKER_RETRY_MAX_SECONDS")
    poll_timeout_seconds: int = Field(default=5, ge=1, alias="WORKER_POLL_TIMEOUT_SECONDS")

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    @field_validator("worker_api_secret")
    @classmethod
    def _secret_length(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError("WORKER_API_SECRET must be at least 32 characters")
        return value

    @field_validator("retention_audience_type")
    @classmethod
    def _audience_type(cls, value: str) -> str:
        if value not in {"ORGANIC", "AD_INSTREAM", "AD_INDISPLAY"}:
            raise ValueError("RETENTION_AUDIENCE_TYPE must be ORGANIC, AD_INSTREAM or AD_INDISPLAY")
        return value

    @field_validator(
        "supabase_url",
        "supabase_secret_key",
        "youtube_api_key",
        "google_oauth_client_id",
        "google_oauth_client_secret",
        "token_encryption_key",
        "ffmpeg_path",
        "ffprobe_path",
        "caption_fonts_dir",
        "whisper_language",
        "anthropic_api_key",
        mode="before",
    )
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        return None if isinstance(value, str) and value.strip() == "" else value

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_secret_key)

    @property
    def google_oauth_configured(self) -> bool:
        return bool(
            self.google_oauth_client_id and self.google_oauth_client_secret and self.token_encryption_key
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
