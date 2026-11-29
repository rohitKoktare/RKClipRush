from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from app.media.cache import SourceCache


class FakeStorage:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.downloads: list[str] = []

    def signed_url(self, bucket: str, path: str, expires_seconds: int = 3600) -> str:
        return f"http://x/{bucket}/{path}"

    def upload(self, bucket: str, path: str, file: Path, content_type: str | None = None) -> None:
        raise NotImplementedError

    def download(self, bucket: str, path: str, dest: Path) -> None:
        self.downloads.append(path)
        dest.write_bytes(self.files[path])


def test_first_use_downloads_and_later_uses_reuse(tmp_path: Path) -> None:
    storage = FakeStorage({"a.mp4": b"x" * 100})
    cache = SourceCache(tmp_path, max_bytes=1000)
    fetched: list[bool] = []

    first = cache.ensure(storage, "b", "a.mp4", 100, on_fetch=lambda: fetched.append(True))
    second = cache.ensure(storage, "b", "a.mp4", 100, on_fetch=lambda: fetched.append(True))

    assert first == second and first is not None and first.read_bytes() == b"x" * 100
    assert storage.downloads == ["a.mp4"] and fetched == [True]  # only the first call fetched


def test_a_file_bigger_than_the_cache_is_not_copied(tmp_path: Path) -> None:
    storage = FakeStorage({"big.mp4": b"x" * 500})
    assert SourceCache(tmp_path, max_bytes=100).ensure(storage, "b", "big.mp4", 500) is None
    assert storage.downloads == []


def test_least_recently_used_files_are_evicted(tmp_path: Path) -> None:
    storage = FakeStorage({"a.mp4": b"a" * 400, "b.mp4": b"b" * 400, "c.mp4": b"c" * 400})
    cache = SourceCache(tmp_path, max_bytes=1000)
    a = cache.ensure(storage, "s", "a.mp4", 400)
    b = cache.ensure(storage, "s", "b.mp4", 400)
    assert a and b
    os.utime(a, (time.time() - 100, time.time() - 100))  # a is older than b
    c = cache.ensure(storage, "s", "c.mp4", 400)  # 1200 > 1000: something must go

    assert c is not None and c.exists() and b.exists() and not a.exists()


def test_a_partial_or_wrong_size_download_is_not_kept(tmp_path: Path) -> None:
    storage = FakeStorage({"a.mp4": b"x" * 50})  # storage returns fewer bytes than the row says
    cache = SourceCache(tmp_path, max_bytes=1000)
    with pytest.raises(OSError, match="expected 100"):
        cache.ensure(storage, "s", "a.mp4", 100)
    assert list(tmp_path.iterdir()) == []  # no .part file and no bad cache entry


def test_a_cached_file_of_the_wrong_size_is_fetched_again(tmp_path: Path) -> None:
    storage = FakeStorage({"a.mp4": b"y" * 100})
    cache = SourceCache(tmp_path, max_bytes=1000)
    stale = cache.path_for("s", "a.mp4")
    stale.write_bytes(b"old")
    result = cache.ensure(storage, "s", "a.mp4", 100)
    assert result is not None and result.read_bytes() == b"y" * 100


def test_stale_partial_downloads_are_cleaned_up(tmp_path: Path) -> None:
    storage = FakeStorage({"a.mp4": b"x"})
    part = tmp_path / "leftover.mp4.part"
    part.write_bytes(b"junk")
    os.utime(part, (time.time() - 7200, time.time() - 7200))
    SourceCache(tmp_path, 1000).ensure(storage, "s", "a.mp4", 1)
    assert not part.exists()


def test_different_objects_get_different_files(tmp_path: Path) -> None:
    cache = SourceCache(tmp_path, 1000)
    assert cache.path_for("s", "org/p/a.mp4") != cache.path_for("s", "org/p/b.mp4")
    assert cache.path_for("s", "org/p/a.mp4").suffix == ".mp4"
