"""HTTP contracts. Mirror packages/api-contracts/src/jobs.ts (camelCase on the wire)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.domain.enums import JobStatus, JobType


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class EnqueueJobRequest(CamelModel):
    job_id: UUID
    type: JobType
    idempotency_key: str = Field(min_length=1, max_length=200)
    payload: dict[str, Any] = Field(default_factory=dict)
    max_attempts: int = Field(default=3, ge=1, le=10)


class EnqueueJobResponse(CamelModel):
    job_id: str
    duplicate: bool


class JobStatusResponse(CamelModel):
    job_id: str
    type: JobType
    status: JobStatus
    progress: int
    stage: str | None
    attempts: int
    max_attempts: int
    error_code: str | None
    error_message: str | None


class ConnectYouTubeRequest(CamelModel):
    code: str = Field(min_length=1, max_length=2048)
    code_verifier: str = Field(min_length=43, max_length=128)
    redirect_uri: str = Field(min_length=1, max_length=500)
    organization_id: UUID
    user_id: UUID


class ConnectYouTubeResponse(CamelModel):
    connection_id: str
    channel_id: str
    channel_title: str
    linked_projects: int


class DisconnectYouTubeRequest(CamelModel):
    organization_id: UUID


class ComponentStatus(CamelModel):
    status: str
    detail: str | None = None


class ScriptWriterCapability(CamelModel):
    available: bool
    provider: str | None = None
    model: str | None = None
    #: True when using it costs money per script (the hosted API), so the UI can say so.
    paid: bool = False


class CapabilitiesResponse(CamelModel):
    script_writer: ScriptWriterCapability


class ReadinessResponse(CamelModel):
    status: str
    redis: ComponentStatus
    supabase: ComponentStatus
    ffmpeg: ComponentStatus
    ffprobe: ComponentStatus
    youtube_data_api: ComponentStatus
    google_oauth: ComponentStatus
    queue: dict[str, int] | None = None
