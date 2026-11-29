"""Supabase Storage access for the worker (service-role key).

Source videos are read through short-lived signed URLs, so ffmpeg can seek over
HTTP range requests and fetch only the part of a multi-GB file that a clip
needs, instead of downloading the whole upload for every short.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

import httpx

from app.jobs.errors import PermanentJobError, RetryableJobError
from app.supabase_repo import supabase_headers


class Storage(Protocol):
    def signed_url(self, bucket: str, path: str, expires_seconds: int = 3600) -> str: ...
    def upload(self, bucket: str, path: str, file: Path, content_type: str | None = None) -> None: ...
    def download(self, bucket: str, path: str, dest: Path) -> None: ...
    def remove(self, bucket: str, paths: list[str]) -> None: ...


def _check_path(path: str) -> str:
    if path.startswith("/") or ".." in path.split("/") or "\\" in path:
        raise PermanentJobError("Invalid storage path.", code="bad_storage_path")
    return quote(path, safe="/")


class SupabaseStorage:
    def __init__(self, base_url: str, secret_key: str, client: httpx.Client | None = None) -> None:
        self._base = f"{base_url.rstrip('/')}/storage/v1"
        self._headers = supabase_headers(secret_key)
        self._client = client or httpx.Client(timeout=httpx.Timeout(30.0, read=600.0, write=600.0))

    def signed_url(self, bucket: str, path: str, expires_seconds: int = 3600) -> str:
        try:
            res = self._client.post(
                f"{self._base}/object/sign/{bucket}/{_check_path(path)}",
                json={"expiresIn": expires_seconds},
                headers=self._headers,
            )
        except httpx.HTTPError as exc:
            raise RetryableJobError(f"Storage unreachable: {exc}", code="storage_unavailable") from exc
        if res.status_code == 404:
            raise PermanentJobError("The uploaded file was not found in storage.", code="source_missing")
        if res.status_code >= 500:
            raise RetryableJobError(f"Storage error {res.status_code}", code="storage_unavailable")
        if res.status_code >= 400:
            raise PermanentJobError(
                f"Storage rejected the request ({res.status_code}).", code="storage_error"
            )
        return f"{self._base}{res.json()['signedURL']}"

    def download(self, bucket: str, path: str, dest: Path) -> None:
        """Streams an object to `dest` through a signed URL (never loads it into memory)."""
        url = self.signed_url(bucket, path, 3600)
        try:
            with self._client.stream("GET", url) as res:
                if res.status_code >= 500:
                    raise RetryableJobError(f"Storage error {res.status_code}", code="storage_unavailable")
                if res.status_code >= 400:
                    raise PermanentJobError(
                        f"Could not read the file ({res.status_code}).", code="source_missing"
                    )
                with dest.open("wb") as handle:
                    for chunk in res.iter_bytes(1 << 20):
                        handle.write(chunk)
        except httpx.HTTPError as exc:
            raise RetryableJobError(f"Storage unreachable: {exc}", code="storage_unavailable") from exc

    def remove(self, bucket: str, paths: list[str]) -> None:
        """Deletes objects; missing ones are ignored."""
        if not paths:
            return
        try:
            res = self._client.request(
                "DELETE",
                f"{self._base}/object/{bucket}",
                json={"prefixes": [_check_path(p) for p in paths]},
                headers=self._headers,
            )
        except httpx.HTTPError as exc:
            raise RetryableJobError(f"Storage unreachable: {exc}", code="storage_unavailable") from exc
        if res.status_code >= 500:
            raise RetryableJobError(f"Storage error {res.status_code}", code="storage_unavailable")

    def upload(self, bucket: str, path: str, file: Path, content_type: str | None = None) -> None:
        headers = {
            **self._headers,
            "Content-Type": content_type or mimetypes.guess_type(file.name)[0] or "application/octet-stream",
            "x-upsert": "true",
        }
        try:
            with file.open("rb") as handle:
                res = self._client.post(
                    f"{self._base}/object/{bucket}/{_check_path(path)}", content=handle, headers=headers
                )
        except httpx.HTTPError as exc:
            raise RetryableJobError(f"Storage unreachable: {exc}", code="storage_unavailable") from exc
        if res.status_code >= 500:
            raise RetryableJobError(f"Storage error {res.status_code}", code="storage_unavailable")
        if res.status_code >= 400:
            raise PermanentJobError(
                f"Upload rejected ({res.status_code}): {res.text[:200]}", code="storage_error"
            )
