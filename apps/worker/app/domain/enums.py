"""Canonical enum values.

MUST stay in sync with packages/shared-types/src/enums.ts and the Postgres enum
types in supabase/migrations. tests/test_contract_sync.py enforces this.
"""

from __future__ import annotations

from enum import StrEnum


class OrgRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class ProjectStatus(StrEnum):
    DRAFT = "draft"
    AWAITING_SOURCE = "awaiting_source"
    PROCESSING = "processing"
    READY_FOR_REVIEW = "ready_for_review"
    EXPORTING = "exporting"
    COMPLETED = "completed"
    FAILED = "failed"
    ARCHIVED = "archived"


class JobType(StrEnum):
    DIAGNOSTIC = "diagnostic"
    METADATA_FETCH = "metadata_fetch"
    RETENTION_FETCH = "retention_fetch"
    MEDIA_EXTRACT = "media_extract"
    AI_ANALYSIS = "ai_analysis"
    HIGHLIGHT_SCORING = "highlight_scoring"
    CLIP_RENDER = "clip_render"
    CAPTION_GENERATE = "caption_generate"
    EXPORT_BUNDLE = "export_bundle"
    PUBLIC_DISCOVERY = "public_discovery"
    HIGHLIGHT_DETECT = "highlight_detect"
    SCRIPT_GENERATE = "script_generate"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SignalType(StrEnum):
    REPLAY_INTENSITY = "replay_intensity"
    VISUAL_EXCITEMENT = "visual_excitement"
    AUDIO_EXCITEMENT = "audio_excitement"
    AUDIENCE_RETENTION = "audience_retention"
    DIALOGUE_CONTEXT = "dialogue_context"


class SignalAvailability(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    ERROR = "error"


class HighlightCategory(StrEnum):
    POLICE_CHASE = "police_chase"
    CAR_CRASH = "car_crash"
    EXPLOSION = "explosion"
    COMBAT = "combat"
    FUNNY_NPC = "funny_npc"
    UNEXPECTED_EVENT = "unexpected_event"
    EXCITING_REACTION = "exciting_reaction"
    OTHER = "other"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ClipStatus(StrEnum):
    DRAFT = "draft"
    RENDERING = "rendering"
    RENDERED = "rendered"
    FAILED = "failed"


class SourceVideoStatus(StrEnum):
    PENDING_UPLOAD = "pending_upload"
    UPLOADED = "uploaded"
    PROBING = "probing"
    READY = "ready"
    FAILED = "failed"


class RightsBasis(StrEnum):
    OWN_CONTENT = "own_content"
    LICENSED = "licensed"
    WRITTEN_PERMISSION = "written_permission"


class ExportKind(StrEnum):
    SINGLE = "single"
    BATCH_ZIP = "batch_zip"


class ExportStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"
    EXPIRED = "expired"


CLIP_DURATIONS: tuple[int, ...] = (15, 30, 45, 60)
