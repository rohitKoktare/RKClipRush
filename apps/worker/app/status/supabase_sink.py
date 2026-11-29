"""Mirrors job state into Supabase `processing_jobs` so the web app can show it.

Uses PostgREST with the service-role (secret) key, which bypasses RLS. The key
lives only in the worker's environment, never in the web app or browser.

A failed status write must not fail the job itself, so errors are logged and
swallowed; the job's outcome is still in Redis.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

from app.domain.enums import JobStatus
from app.supabase_repo import supabase_headers

log = logging.getLogger(__name__)


class StatusSink(Protocol):
    def update(self, job_id: str, fields: dict[str, Any]) -> None: ...


class NullStatusSink:
    """Used when Supabase is not configured."""

    def update(self, job_id: str, fields: dict[str, Any]) -> None:
        return None


class SupabaseStatusSink:
    def __init__(self, base_url: str, secret_key: str, client: httpx.Client | None = None) -> None:
        headers = {**supabase_headers(secret_key), "Prefer": "return=minimal"}
        self._client = client or httpx.Client(timeout=10.0)
        self._url = f"{base_url.rstrip('/')}/rest/v1/processing_jobs"
        self._headers = headers

    def update(self, job_id: str, fields: dict[str, Any]) -> None:
        try:
            res = self._client.patch(
                self._url, params={"id": f"eq.{job_id}"}, json=fields, headers=self._headers
            )
            res.raise_for_status()
        except httpx.HTTPError as exc:
            log.error("failed to write job status to Supabase: %s", exc, extra={"job_id": job_id})


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def status_fields(status: JobStatus, **extra: Any) -> dict[str, Any]:
    """Builds a processing_jobs patch for a status transition."""
    fields: dict[str, Any] = {"status": status.value, **extra}
    if status is JobStatus.RUNNING:
        fields.setdefault("started_at", now_iso())
    if status in (JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED):
        fields.setdefault("finished_at", now_iso())
    return fields
