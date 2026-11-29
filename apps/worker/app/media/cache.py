"""Local cache of source videos.

FFmpeg seeking over HTTP is very slow for many MP4 files (measured: ~75 s to read 30 s of
audio from a 148 MB file, against 0.1 s from a local copy). So each source is downloaded
once, reused by every short made from it, and the least recently used files are evicted
when the cache is full. A file larger than the whole cache is not copied; callers then
fall back to reading it over a signed URL.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

from app.storage import Storage

log = logging.getLogger(__name__)

PART_MAX_AGE_SECONDS = 3600


class SourceCache:
    def __init__(self, directory: Path, max_bytes: int) -> None:
        self.directory = directory
        self.max_bytes = max_bytes

    def path_for(self, bucket: str, path: str) -> Path:
        digest = hashlib.sha256(f"{bucket}/{path}".encode()).hexdigest()[:40]
        return self.directory / f"{digest}{Path(path).suffix.lower()[:8]}"

    def ensure(
        self,
        storage: Storage,
        bucket: str,
        path: str,
        size_bytes: int | None,
        on_fetch: Callable[[], None] | None = None,
    ) -> Path | None:
        """Returns the local copy (downloading it first if needed), or None if it cannot be cached."""
        if size_bytes is not None and size_bytes > self.max_bytes:
            return None
        self.directory.mkdir(parents=True, exist_ok=True)
        self._remove_stale_parts()
        target = self.path_for(bucket, path)

        if target.exists() and (size_bytes is None or target.stat().st_size == size_bytes):
            os.utime(target)  # mark as recently used
            return target

        self._make_room(size_bytes or 0, keep=target)
        if on_fetch:
            on_fetch()
        part = target.with_suffix(target.suffix + ".part")
        try:
            storage.download(bucket, path, part)
            if size_bytes is not None and part.stat().st_size != size_bytes:
                raise OSError(f"downloaded {part.stat().st_size} bytes, expected {size_bytes}")
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)
        return target

    def _make_room(self, needed: int, keep: Path) -> None:
        files = [f for f in self.directory.iterdir() if f.is_file() and f != keep and f.suffix != ".part"]
        used = sum(f.stat().st_size for f in files)
        for old in sorted(files, key=lambda f: f.stat().st_mtime):  # least recently used first
            if used + needed <= self.max_bytes:
                break
            used -= old.stat().st_size
            old.unlink(missing_ok=True)
            log.info("evicted cached source %s", old.name)

    def _remove_stale_parts(self) -> None:
        cutoff = time.time() - PART_MAX_AGE_SECONDS
        for part in self.directory.glob("*.part"):
            if part.stat().st_mtime < cutoff:
                part.unlink(missing_ok=True)
