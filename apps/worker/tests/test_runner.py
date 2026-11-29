from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from app.domain.enums import JobStatus, JobType
from app.jobs.context import JobContext, cleanup_stale_work_dirs
from app.jobs.errors import RetryableJobError
from app.jobs.handlers import HANDLERS
from app.queue.redis_queue import RedisJobQueue
from app.runner import JobRunner
from app.status.supabase_sink import SupabaseStatusSink

from .conftest import FakeClock

JOB = "33333333-3333-4333-8333-333333333333"


class RecordingSink:
    def __init__(self) -> None:
        self.updates: list[tuple[str, dict[str, Any]]] = []

    def update(self, job_id: str, fields: dict[str, Any]) -> None:
        self.updates.append((job_id, fields))

    def statuses(self) -> list[str]:
        return [f["status"] for _, f in self.updates if "status" in f]


def test_diagnostic_job_runs_end_to_end(queue: RedisJobQueue, tmp_path: Path) -> None:
    sink = RecordingSink()
    runner = JobRunner(queue=queue, sink=sink, work_root=tmp_path)
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "diag-1")

    job = runner.run_once(timeout_seconds=1)

    assert job is not None
    assert job.status is JobStatus.SUCCEEDED
    assert job.result is not None and job.result["tempStorage"] is True
    assert set(job.result["tools"]) == {"ffmpeg", "ffprobe"}
    assert sink.statuses() == ["running", "succeeded"]
    assert any(f.get("stage") == "Checking media tools" for _, f in sink.updates)
    # The job's temp dir is removed afterwards.
    assert list(tmp_path.iterdir()) == []


def test_crashing_handler_is_retried_and_temp_dir_cleaned(
    queue: RedisJobQueue, clock: FakeClock, tmp_path: Path
) -> None:
    calls: list[Path] = []

    def flaky(ctx: JobContext) -> dict[str, Any]:
        calls.append(ctx.work_dir)
        (ctx.work_dir / "partial.bin").write_bytes(b"x")
        if len(calls) == 1:
            raise RuntimeError("transient")
        return {"ok": True}

    sink = RecordingSink()
    runner = JobRunner(queue=queue, sink=sink, work_root=tmp_path, handlers={JobType.DIAGNOSTIC: flaky})
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "k")

    first = runner.run_once(1)
    assert first is not None and first.status is JobStatus.QUEUED
    assert first.error_code == "unexpected_error"
    assert not calls[0].exists()

    clock.advance(10)
    second = runner.run_once(1)
    assert second is not None and second.status is JobStatus.SUCCEEDED
    assert second.attempts == 2
    assert sink.statuses() == ["running", "queued", "running", "succeeded"]


def test_retryable_error_exhausts_attempts(queue: RedisJobQueue, clock: FakeClock, tmp_path: Path) -> None:
    def always_rate_limited(_ctx: JobContext) -> dict[str, Any]:
        raise RetryableJobError("rate limited", code="rate_limited")

    runner = JobRunner(
        queue=queue,
        sink=RecordingSink(),
        work_root=tmp_path,
        handlers={JobType.DIAGNOSTIC: always_rate_limited},
    )
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "k", max_attempts=2)
    runner.run_once(1)
    clock.advance(60)
    final = runner.run_once(1)
    assert final is not None and final.status is JobStatus.FAILED and final.error_code == "rate_limited"


def test_permanent_error_fails_without_retry(queue: RedisJobQueue, tmp_path: Path) -> None:
    runner = JobRunner(queue=queue, sink=RecordingSink(), work_root=tmp_path, handlers=HANDLERS)
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "k", {"fail": "permanent"}, max_attempts=3)
    job = runner.run_once(1)
    assert job is not None
    assert job.status is JobStatus.FAILED
    assert job.attempts == 1
    assert job.error_code == "diagnostic_forced_failure"


def test_job_without_handler_fails_permanently(queue: RedisJobQueue, tmp_path: Path) -> None:
    runner = JobRunner(queue=queue, sink=RecordingSink(), work_root=tmp_path, handlers={})
    queue.enqueue(JOB, JobType.CLIP_RENDER, "k")
    job = runner.run_once(1)
    assert job is not None and job.status is JobStatus.FAILED and job.error_code == "no_handler"


def test_cleanup_stale_work_dirs(tmp_path: Path) -> None:
    old = tmp_path / "job-old"
    old.mkdir()
    keep = tmp_path / "not-a-job"
    keep.mkdir()
    removed = cleanup_stale_work_dirs(tmp_path, max_age_hours=1, now=old.stat().st_mtime + 7200)
    assert removed == [old]
    assert keep.exists()


def test_supabase_sink_patches_processing_jobs() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(204)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    sink = SupabaseStatusSink("https://abc.supabase.co/", "sb_secret_test", client=client)
    sink.update(JOB, {"status": "running"})

    request = seen[0]
    assert request.method == "PATCH"
    assert str(request.url) == f"https://abc.supabase.co/rest/v1/processing_jobs?id=eq.{JOB}"
    assert request.headers["apikey"] == "sb_secret_test"
    assert "authorization" not in request.headers  # new-style keys are not JWTs


def test_supabase_sink_swallows_errors() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(500)))
    sink = SupabaseStatusSink("https://abc.supabase.co", "eyJlegacy", client=client)
    sink.update(JOB, {"status": "running"})  # must not raise
