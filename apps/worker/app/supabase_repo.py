"""Supabase data access for the worker (PostgREST over HTTPS, service-role key).

The service-role key bypasses RLS, so every query here filters explicitly by
id/organization. This module is the only place the worker touches the database.

Errors are raised as job errors so handlers need no extra mapping:
network problems and 5xx -> RetryableJobError, other 4xx -> PermanentJobError.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, cast

import httpx

from app.jobs.errors import PermanentJobError, RetryableJobError


def supabase_headers(secret_key: str) -> dict[str, str]:
    headers = {"apikey": secret_key, "Content-Type": "application/json"}
    # Legacy service_role keys are JWTs and also go in Authorization;
    # new "sb_secret_..." keys are sent only as `apikey`.
    if secret_key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {secret_key}"
    return headers


def bytea_to_hex(data: bytes) -> str:
    """PostgREST accepts bytea as a JSON string in Postgres hex format."""
    return "\\x" + data.hex()


def hex_to_bytes(value: str) -> bytes:
    if not value.startswith("\\x"):
        raise PermanentJobError("unexpected bytea encoding from database", code="db_decode_error")
    return bytes.fromhex(value[2:])


class Repository(Protocol):
    """What handlers need from the database. Implemented by SupabaseRepository and test fakes."""

    def get_project(self, project_id: str) -> dict[str, Any] | None: ...
    def update_project(self, project_id: str, fields: dict[str, Any]) -> None: ...
    def find_connection_id(self, organization_id: str, channel_id: str) -> str | None: ...
    def get_connection(self, connection_id: str) -> dict[str, Any] | None: ...
    def update_connection(self, connection_id: str, fields: dict[str, Any]) -> None: ...
    def upsert_connection(self, row: dict[str, Any]) -> str: ...
    def get_refresh_token_ciphertext(self, connection_id: str) -> bytes | None: ...
    def upsert_connection_secret(self, connection_id: str, refresh_token_ciphertext: bytes) -> None: ...
    def delete_connection_secret(self, connection_id: str) -> None: ...
    def link_projects_to_connection(
        self, organization_id: str, channel_id: str, connection_id: str
    ) -> int: ...
    def unlink_projects_from_connection(self, connection_id: str) -> None: ...
    def upsert_retention_points(self, rows: list[dict[str, Any]]) -> None: ...
    def upsert_video_signals(self, rows: list[dict[str, Any]]) -> None: ...
    def list_stale_queued_jobs(self, older_than_seconds: int, limit: int = 50) -> list[dict[str, Any]]: ...
    def replace_discovery_candidates(self, project_id: str, rows: list[dict[str, Any]]) -> None: ...
    def replace_media_candidates(
        self, project_id: str, items: list[tuple[dict[str, Any], list[dict[str, Any]]]]
    ) -> None: ...
    def get_source_video(self, source_video_id: str) -> dict[str, Any] | None: ...
    def update_source_video(self, source_video_id: str, fields: dict[str, Any]) -> None: ...
    def get_clip(self, clip_id: str) -> dict[str, Any] | None: ...
    def update_clip(self, clip_id: str, fields: dict[str, Any]) -> None: ...
    def get_caption_template_style(self, template_id: str) -> dict[str, Any] | None: ...
    def get_audio_track(self, track_id: str) -> dict[str, Any] | None: ...
    def count_jobs_since(self, organization_id: str, job_type: str, since_iso: str) -> int: ...
    def get_export(self, export_id: str) -> dict[str, Any] | None: ...
    def update_export(self, export_id: str, fields: dict[str, Any]) -> None: ...
    def list_export_clips(self, export_id: str) -> list[dict[str, Any]]: ...
    def list_expired_exports(self, organization_id: str, now_iso: str) -> list[dict[str, Any]]: ...
    def list_captions(self, clip_id: str) -> list[dict[str, Any]]: ...
    def replace_captions(self, clip_id: str, rows: list[dict[str, Any]]) -> None: ...


class SupabaseRepository:
    def __init__(self, base_url: str, secret_key: str, client: httpx.Client | None = None) -> None:
        self._rest = f"{base_url.rstrip('/')}/rest/v1"
        self._headers = supabase_headers(secret_key)
        self._client = client or httpx.Client(timeout=15.0)

    # -- transport ----------------------------------------------------------------
    def _request(
        self,
        method: str,
        table: str,
        *,
        params: dict[str, str] | None = None,
        json: Any = None,
        prefer: str | None = None,
    ) -> Any:
        headers = dict(self._headers)
        if prefer:
            headers["Prefer"] = prefer
        try:
            res = self._client.request(
                method, f"{self._rest}/{table}", params=params, json=json, headers=headers
            )
        except httpx.HTTPError as exc:
            raise RetryableJobError(f"Database unreachable: {exc}", code="db_unavailable") from exc
        if res.status_code >= 500 or res.status_code == 429:
            raise RetryableJobError(f"Database error {res.status_code}", code="db_unavailable")
        if res.status_code >= 400:
            raise PermanentJobError(
                f"Database rejected request ({res.status_code}): {res.text[:300]}", code="db_error"
            )
        if not res.content:
            return None
        return res.json()

    def _select_one(self, table: str, params: dict[str, str]) -> dict[str, Any] | None:
        rows = cast(list[dict[str, Any]], self._request("GET", table, params={**params, "limit": "1"}))
        return rows[0] if rows else None

    # -- projects -----------------------------------------------------------------
    def get_project(self, project_id: str) -> dict[str, Any] | None:
        return self._select_one(
            "projects",
            {
                "select": "id,organization_id,status,youtube_video_id,youtube_metadata,youtube_connection_id",
                "id": f"eq.{project_id}",
            },
        )

    def update_project(self, project_id: str, fields: dict[str, Any]) -> None:
        self._request(
            "PATCH", "projects", params={"id": f"eq.{project_id}"}, json=fields, prefer="return=minimal"
        )

    def link_projects_to_connection(self, organization_id: str, channel_id: str, connection_id: str) -> int:
        rows = self._request(
            "PATCH",
            "projects",
            params={
                "organization_id": f"eq.{organization_id}",
                "youtube_metadata->>channelId": f"eq.{channel_id}",
                "select": "id",
            },
            json={"youtube_connection_id": connection_id},
            prefer="return=representation",
        )
        return len(rows or [])

    def unlink_projects_from_connection(self, connection_id: str) -> None:
        self._request(
            "PATCH",
            "projects",
            params={"youtube_connection_id": f"eq.{connection_id}"},
            json={"youtube_connection_id": None},
            prefer="return=minimal",
        )

    # -- YouTube connections ------------------------------------------------------
    def find_connection_id(self, organization_id: str, channel_id: str) -> str | None:
        row = self._select_one(
            "youtube_connections",
            {
                "select": "id",
                "organization_id": f"eq.{organization_id}",
                "channel_id": f"eq.{channel_id}",
                "status": "eq.active",
            },
        )
        return cast(str, row["id"]) if row else None

    def get_connection(self, connection_id: str) -> dict[str, Any] | None:
        return self._select_one(
            "youtube_connections",
            {"select": "id,organization_id,channel_id,status", "id": f"eq.{connection_id}"},
        )

    def update_connection(self, connection_id: str, fields: dict[str, Any]) -> None:
        self._request(
            "PATCH",
            "youtube_connections",
            params={"id": f"eq.{connection_id}"},
            json=fields,
            prefer="return=minimal",
        )

    def upsert_connection(self, row: dict[str, Any]) -> str:
        rows = self._request(
            "POST",
            "youtube_connections",
            params={"on_conflict": "organization_id,channel_id", "select": "id"},
            json=row,
            prefer="resolution=merge-duplicates,return=representation",
        )
        return cast(str, rows[0]["id"])

    def get_refresh_token_ciphertext(self, connection_id: str) -> bytes | None:
        row = self._select_one(
            "youtube_connection_secrets",
            {"select": "encrypted_refresh_token", "connection_id": f"eq.{connection_id}"},
        )
        return hex_to_bytes(row["encrypted_refresh_token"]) if row else None

    def upsert_connection_secret(self, connection_id: str, refresh_token_ciphertext: bytes) -> None:
        self._request(
            "POST",
            "youtube_connection_secrets",
            params={"on_conflict": "connection_id"},
            json={
                "connection_id": connection_id,
                "encrypted_refresh_token": bytea_to_hex(refresh_token_ciphertext),
                "key_version": 1,
            },
            prefer="resolution=merge-duplicates,return=minimal",
        )

    def delete_connection_secret(self, connection_id: str) -> None:
        self._request(
            "DELETE",
            "youtube_connection_secrets",
            params={"connection_id": f"eq.{connection_id}"},
            prefer="return=minimal",
        )

    # -- pipeline output ----------------------------------------------------------
    def upsert_retention_points(self, rows: list[dict[str, Any]]) -> None:
        if rows:
            self._request(
                "POST",
                "retention_points",
                params={"on_conflict": "project_id,elapsed_ratio"},
                json=rows,
                prefer="resolution=merge-duplicates,return=minimal",
            )

    def upsert_video_signals(self, rows: list[dict[str, Any]]) -> None:
        if rows:
            self._request(
                "POST",
                "video_signals",
                params={"on_conflict": "project_id,signal_type,provider"},
                json=rows,
                prefer="resolution=merge-duplicates,return=minimal",
            )

    def replace_discovery_candidates(self, project_id: str, rows: list[dict[str, Any]]) -> None:
        """Replaces this project's comment-derived candidates (idempotent for job retries).

        Deleting highlight_candidates also removes dependent scores/clips links via
        their foreign keys, which only matters for candidates from this detector.
        """
        self._request(
            "DELETE",
            "highlight_candidates",
            params={"project_id": f"eq.{project_id}", "detector": "eq.comment_timestamps"},
            prefer="return=minimal",
        )
        if rows:
            self._request("POST", "highlight_candidates", json=rows, prefer="return=minimal")

    def replace_media_candidates(
        self, project_id: str, items: list[tuple[dict[str, Any], list[dict[str, Any]]]]
    ) -> None:
        """Replaces this project's candidates found from the video file, with their per-signal scores.

        Each item is (candidate row, score rows without candidate_id). Old candidates' scores go
        with them (foreign key cascade); shorts made from them keep working (candidate_id set null).
        """
        self._request(
            "DELETE",
            "highlight_candidates",
            params={"project_id": f"eq.{project_id}", "detector": "eq.media_signals"},
            prefer="return=minimal",
        )
        if not items:
            return
        created = self._request(
            "POST",
            "highlight_candidates",
            params={"select": "id"},
            json=[row for row, _ in items],
            prefer="return=representation",
        )
        scores = [
            {**score, "candidate_id": row["id"]}
            for row, (_, rows) in zip(created, items, strict=True)
            for score in rows
        ]
        if scores:
            self._request("POST", "highlight_scores", json=scores, prefer="return=minimal")

    # -- sources, clips, captions ---------------------------------------------------
    def get_source_video(self, source_video_id: str) -> dict[str, Any] | None:
        return self._select_one(
            "source_videos",
            {
                "select": "id,organization_id,project_id,status,storage_bucket,storage_path,"
                "size_bytes,duration_seconds,width,height,fps,audio_codec",
                "id": f"eq.{source_video_id}",
            },
        )

    def update_source_video(self, source_video_id: str, fields: dict[str, Any]) -> None:
        self._request(
            "PATCH",
            "source_videos",
            params={"id": f"eq.{source_video_id}"},
            json=fields,
            prefer="return=minimal",
        )

    def get_clip(self, clip_id: str) -> dict[str, Any] | None:
        return self._select_one(
            "clips",
            {
                "select": "id,organization_id,project_id,source_video_id,title,start_seconds,end_seconds,"
                "target_duration,caption_template_id,caption_style,crop,audio,status",
                "id": f"eq.{clip_id}",
            },
        )

    def update_clip(self, clip_id: str, fields: dict[str, Any]) -> None:
        self._request("PATCH", "clips", params={"id": f"eq.{clip_id}"}, json=fields, prefer="return=minimal")

    def get_audio_track(self, track_id: str) -> dict[str, Any] | None:
        return self._select_one(
            "audio_tracks",
            {
                "select": "id,organization_id,storage_bucket,storage_path,size_bytes,duration_seconds",
                "id": f"eq.{track_id}",
            },
        )

    def get_export(self, export_id: str) -> dict[str, Any] | None:
        return self._select_one(
            "exports",
            {"select": "id,organization_id,project_id,status,storage_path", "id": f"eq.{export_id}"},
        )

    def update_export(self, export_id: str, fields: dict[str, Any]) -> None:
        self._request(
            "PATCH", "exports", params={"id": f"eq.{export_id}"}, json=fields, prefer="return=minimal"
        )

    def list_export_clips(self, export_id: str) -> list[dict[str, Any]]:
        """The export's shorts in the order they were added."""
        rows = self._request(
            "GET",
            "export_items",
            params={
                "select": "created_at,clips(id,organization_id,title,status,storage_path)",
                "export_id": f"eq.{export_id}",
                "order": "created_at.asc,id.asc",
            },
        )
        return [r["clips"] for r in rows or [] if r.get("clips")]

    def list_expired_exports(self, organization_id: str, now_iso: str) -> list[dict[str, Any]]:
        rows = self._request(
            "GET",
            "exports",
            params={
                "select": "id,storage_path",
                "organization_id": f"eq.{organization_id}",
                "status": "eq.ready",
                "expires_at": f"lt.{now_iso}",
            },
        )
        return list(rows or [])

    def count_jobs_since(self, organization_id: str, job_type: str, since_iso: str) -> int:
        rows = self._request(
            "GET",
            "processing_jobs",
            params={
                "select": "id",
                "organization_id": f"eq.{organization_id}",
                "type": f"eq.{job_type}",
                "created_at": f"gte.{since_iso}",
                "limit": "10001",
            },
        )
        return len(rows or [])

    def get_caption_template_style(self, template_id: str) -> dict[str, Any] | None:
        row = self._select_one("caption_templates", {"select": "style", "id": f"eq.{template_id}"})
        return cast(dict[str, Any], row["style"]) if row else None

    def list_captions(self, clip_id: str) -> list[dict[str, Any]]:
        rows = self._request(
            "GET",
            "captions",
            params={
                "select": "segment_index,start_seconds,end_seconds,text,words,voiceover,source",
                "clip_id": f"eq.{clip_id}",
                "order": "segment_index.asc",
                "limit": "1000",
            },
        )
        return cast(list[dict[str, Any]], rows or [])

    def replace_captions(self, clip_id: str, rows: list[dict[str, Any]]) -> None:
        """Replaces a clip's captions (idempotent for job retries)."""
        self._request("DELETE", "captions", params={"clip_id": f"eq.{clip_id}"}, prefer="return=minimal")
        if rows:
            self._request("POST", "captions", json=rows, prefer="return=minimal")

    # -- jobs -----------------------------------------------------------------------
    def list_stale_queued_jobs(self, older_than_seconds: int, limit: int = 50) -> list[dict[str, Any]]:
        cutoff = (datetime.now(UTC) - timedelta(seconds=older_than_seconds)).isoformat()
        rows = self._request(
            "GET",
            "processing_jobs",
            params={
                "select": "id,organization_id,project_id,type,idempotency_key,payload,max_attempts",
                "status": "eq.queued",
                "queued_at": f"lt.{cutoff}",
                "order": "queued_at.asc",
                "limit": str(limit),
            },
        )
        return cast(list[dict[str, Any]], rows or [])
