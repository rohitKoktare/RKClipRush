"""ZIP export of several shorts with SRT captions."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any

import pytest

from app.config import Settings
from app.domain.enums import JobStatus, JobType
from app.export.bundle import entry_names, slug, srt
from app.jobs.context import JobContext
from app.jobs.deps import Deps
from app.jobs.errors import PermanentJobError
from app.jobs.export_job import export_bundle
from app.queue.redis_queue import JobRecord

from .fakes import FakeRepo
from .test_media import ORG, PROJECT, LocalStorage

EXPORT = "export-1"


class ExportStorage(LocalStorage):
    def __init__(self, files: dict[str, Path]) -> None:
        super().__init__(next(iter(files.values())), files)
        self.removed: list[tuple[str, list[str]]] = []

    def remove(self, bucket: str, paths: list[str]) -> None:
        self.removed.append((bucket, paths))


def test_slug_and_unique_numbered_names() -> None:
    assert slug("Loud, fast action at 12:40!") == "loud-fast-action-at-12-40"
    assert slug("???") == "short" and len(slug("x" * 200)) == 60
    assert entry_names(["Tiger", "Tiger", "?"]) == ["01-tiger", "02-tiger", "03-short"]
    assert entry_names(["a"] * 100)[99] == "100-a"


def test_srt_formats_times_and_skips_empty_lines() -> None:
    rows = [
        {"start_seconds": 2.5, "end_seconds": 61.25, "text": "second  line"},
        {"start_seconds": 0.3, "end_seconds": 2.0, "text": "first"},
        {"start_seconds": 3, "end_seconds": 4, "text": "   "},
        {"start_seconds": 5, "end_seconds": 5, "text": "zero length"},
    ]
    assert (
        srt(rows)
        == "1\n00:00:00,300 --> 00:00:02,000\nfirst\n\n2\n00:00:02,500 --> 00:01:01,250\nsecond line\n"
    )
    assert srt([]) == ""


def clip_row(title: str, status: str = "rendered", path: str | None = None) -> dict[str, Any]:
    return {
        "organization_id": ORG,
        "project_id": PROJECT,
        "title": title,
        "status": status,
        "storage_path": path,
    }


def export_ctx(repo: FakeRepo, storage: ExportStorage, work: Path) -> JobContext:
    work.mkdir(parents=True, exist_ok=True)
    deps = Deps(settings=Settings(), repo=repo, storage=storage)
    job = JobRecord(
        "job-e",
        JobType.EXPORT_BUNDLE,
        {"exportId": EXPORT},
        "k",
        1,
        3,
        JobStatus.RUNNING,
        0,
        None,
        None,
        None,
    )
    return JobContext(job=job, work_dir=work, report=lambda _p, _s: None, deps=deps)


def test_export_bundles_rendered_shorts_with_captions(tmp_path: Path) -> None:
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    a.write_bytes(b"A" * 1000)
    b.write_bytes(b"B" * 2000)
    repo = FakeRepo(
        clips={
            "c1": clip_row("Tiger attack", path="o/p/c1.mp4"),
            "c2": clip_row("World flips", path="o/p/c2.mp4"),
            "c3": clip_row("Not rendered", status="draft"),
        },
        captions={"c1": [{"segment_index": 0, "start_seconds": 0.3, "end_seconds": 2, "text": "Watch this"}]},
    )
    repo.exports[EXPORT] = {"organization_id": ORG, "status": "queued"}
    repo.export_items[EXPORT] = ["c1", "c2", "c3"]
    storage = ExportStorage({"o/p/c1.mp4": a, "o/p/c2.mp4": b})

    result = export_bundle(export_ctx(repo, storage, tmp_path / "work"))

    assert result["clips"] == 2 and result["skipped"] == 1
    export = repo.exports[EXPORT]
    assert export["status"] == "ready" and export["storage_path"] == f"{ORG}/exports/{EXPORT}.zip"
    assert export["size_bytes"] == result["sizeBytes"] and export["expires_at"]
    data = storage.uploads[f"exports/{ORG}/exports/{EXPORT}.zip"]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert sorted(z.namelist()) == [
            "01-tiger-attack.mp4",
            "01-tiger-attack.srt",
            "02-world-flips.mp4",
            "README.txt",
        ]
        assert z.read("01-tiger-attack.mp4") == b"A" * 1000  # stored byte for byte
        assert z.getinfo("02-world-flips.mp4").compress_type == zipfile.ZIP_STORED
        assert "Watch this" in z.read("01-tiger-attack.srt").decode()
        assert "Tiger attack" in z.read("README.txt").decode()


def test_export_with_nothing_rendered_fails_clearly(tmp_path: Path) -> None:
    repo = FakeRepo(clips={"c1": clip_row("Draft", status="draft")})
    repo.exports[EXPORT] = {"organization_id": ORG, "status": "queued"}
    repo.export_items[EXPORT] = ["c1"]
    dummy = tmp_path / "x.mp4"
    dummy.write_bytes(b"x")
    with pytest.raises(PermanentJobError, match="rendered"):
        export_bundle(export_ctx(repo, ExportStorage({"x": dummy}), tmp_path / "w"))
    assert repo.exports[EXPORT]["status"] == "failed" and repo.exports[EXPORT]["error_message"]


def test_export_removes_this_workspaces_expired_zips(tmp_path: Path) -> None:
    a = tmp_path / "a.mp4"
    a.write_bytes(b"A")
    repo = FakeRepo(clips={"c1": clip_row("One", path="o/p/c1.mp4")})
    repo.exports[EXPORT] = {"organization_id": ORG, "status": "queued"}
    repo.exports["old"] = {
        "organization_id": ORG,
        "status": "ready",
        "storage_path": f"{ORG}/exports/old.zip",
        "expires_at": "2000-01-01T00:00:00+00:00",
    }
    repo.exports["other-org"] = {
        "organization_id": "org-2",
        "status": "ready",
        "storage_path": "org-2/exports/x.zip",
        "expires_at": "2000-01-01T00:00:00+00:00",
    }
    repo.export_items[EXPORT] = ["c1"]
    storage = ExportStorage({"o/p/c1.mp4": a})
    result = export_bundle(export_ctx(repo, storage, tmp_path / "w"))
    assert result["expiredRemoved"] == 1
    assert storage.removed == [("exports", [f"{ORG}/exports/old.zip"])]
    assert repo.exports["old"]["status"] == "expired" and repo.exports["other-org"]["status"] == "ready"
