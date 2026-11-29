"""Job execution loop.

python -m app.runner     # run the consumer (one job at a time; scale with replicas)
"""

from __future__ import annotations

import logging
import signal
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType

from redis import Redis

from app.config import Settings, get_settings
from app.domain.enums import JobStatus, JobType
from app.jobs.context import JobContext, cleanup_stale_work_dirs, job_work_dir
from app.jobs.deps import Deps, build_deps
from app.jobs.errors import JobError
from app.jobs.handlers import HANDLERS, Handler
from app.logging_setup import configure_logging
from app.queue.redis_queue import JobRecord, QueueConfig, RedisJobQueue
from app.status.supabase_sink import NullStatusSink, StatusSink, SupabaseStatusSink, status_fields

log = logging.getLogger(__name__)


@dataclass
class JobRunner:
    queue: RedisJobQueue
    sink: StatusSink
    work_root: Path
    handlers: Mapping[JobType, Handler] = field(default_factory=lambda: HANDLERS)
    poll_timeout_seconds: int = 5
    deps: Deps = field(default_factory=lambda: Deps(settings=Settings()))
    reconcile_interval_seconds: int = 30
    stop_event: threading.Event = field(default_factory=threading.Event)
    _last_reconcile: float = field(default=0.0, init=False)

    def reconcile(self) -> int:
        """Re-enqueues processing_jobs rows still `queued` in Postgres (outbox recovery).

        Covers a failed web -> worker dispatch, a Redis flush, or rows created
        while the worker was down. Duplicates are ignored by the queue (same job id).
        """
        repo = self.deps.repo
        if repo is None:
            return 0
        enqueued = 0
        for row in repo.list_stale_queued_jobs(older_than_seconds=self.reconcile_interval_seconds):
            try:
                job_type = JobType(row["type"])
            except ValueError:
                continue
            if job_type not in self.handlers:
                continue
            payload = dict(row.get("payload") or {})
            if row.get("project_id"):
                payload["projectId"] = row["project_id"]
            result = self.queue.enqueue(
                job_id=row["id"],
                job_type=job_type,
                idempotency_key=f"{row['organization_id']}:{row['idempotency_key']}",
                payload=payload,
                max_attempts=int(row.get("max_attempts") or 3),
            )
            enqueued += 0 if result.duplicate else 1
        if enqueued:
            log.info("reconciled %d queued job(s) from the database", enqueued)
        return enqueued

    def _maybe_reconcile(self) -> None:
        now = time.monotonic()
        if now - self._last_reconcile >= self.reconcile_interval_seconds:
            self._last_reconcile = now
            try:
                self.reconcile()
            except Exception:
                log.exception("reconcile failed")

    def run_once(self, timeout_seconds: int = 5) -> JobRecord | None:
        """Claims and runs at most one job. Returns the job's final record, if any."""
        self.queue.recover_stale()
        job = self.queue.claim(timeout_seconds)
        if job is None:
            return None
        extra = {"job_id": job.id, "job_type": job.type.value, "attempt": job.attempts}
        log.info("job started", extra=extra)
        self.sink.update(job.id, status_fields(JobStatus.RUNNING, attempts=job.attempts, progress=0))

        handler = self.handlers.get(job.type)
        if handler is None:
            self._fail(job, "no_handler", f"No handler for job type {job.type.value}.", retryable=False)
            return self.queue.get(job.id)

        stop_heartbeat = threading.Event()
        heartbeat = threading.Thread(target=self._heartbeat, args=(job.id, stop_heartbeat), daemon=True)
        heartbeat.start()
        try:
            with job_work_dir(self.work_root, job.id) as work_dir:
                ctx = JobContext(
                    job=job,
                    work_dir=work_dir,
                    report=lambda p, s: self._progress(job.id, p, s),
                    deps=self.deps,
                )
                result = handler(ctx)
        except JobError as exc:
            self._fail(job, exc.code, str(exc), retryable=exc.retryable)
        except Exception as exc:
            log.exception("job crashed", extra=extra)
            self._fail(job, "unexpected_error", f"{type(exc).__name__}: {exc}", retryable=True)
        else:
            self.queue.complete(job.id, result)
            self.sink.update(
                job.id,
                status_fields(
                    JobStatus.SUCCEEDED,
                    progress=100,
                    stage="Done",
                    result=result,
                    error_code=None,
                    error_message=None,
                ),
            )
            log.info("job succeeded", extra=extra)
        finally:
            stop_heartbeat.set()
            heartbeat.join(timeout=1)
        return self.queue.get(job.id)

    def run_forever(self) -> None:
        log.info("worker started")
        while not self.stop_event.is_set():
            try:
                self._maybe_reconcile()
                self.run_once(self.poll_timeout_seconds)
            except Exception:
                # Redis outage etc.: back off instead of spinning.
                log.exception("worker loop error; retrying in 5s")
                self.stop_event.wait(5)
        log.info("worker stopped")

    def _progress(self, job_id: str, percent: int, stage: str | None) -> None:
        self.queue.set_progress(job_id, percent, stage)
        self.sink.update(job_id, {"progress": max(0, min(100, percent)), "stage": stage})

    def _heartbeat(self, job_id: str, stop: threading.Event) -> None:
        interval = max(1.0, self.queue.config.lease_seconds / 3)
        while not stop.wait(interval):
            self.queue.heartbeat(job_id)

    def _fail(self, job: JobRecord, code: str, message: str, *, retryable: bool) -> None:
        outcome = self.queue.fail(job.id, code, message, retryable=retryable)
        self.sink.update(job.id, status_fields(outcome, error_code=code, error_message=message[:2000]))
        log.warning(
            "job failed (%s)",
            "will retry" if outcome is JobStatus.QUEUED else "giving up",
            extra={"job_id": job.id, "job_type": job.type.value, "attempt": job.attempts},
        )


def build_queue(settings: Settings, redis: Redis | None = None) -> RedisJobQueue:
    return RedisJobQueue(
        redis=redis or Redis.from_url(settings.redis_url),
        config=QueueConfig(
            prefix=settings.redis_key_prefix,
            lease_seconds=settings.lease_seconds,
            retry_base_seconds=settings.retry_base_seconds,
            retry_max_seconds=settings.retry_max_seconds,
        ),
    )


def build_sink(settings: Settings) -> StatusSink:
    if settings.supabase_url and settings.supabase_secret_key:
        return SupabaseStatusSink(settings.supabase_url, settings.supabase_secret_key.get_secret_value())
    log.warning("Supabase not configured: job status is kept in Redis only")
    return NullStatusSink()


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    cleanup_stale_work_dirs(settings.temp_dir, settings.temp_max_age_hours)
    runner = JobRunner(
        queue=build_queue(settings),
        sink=build_sink(settings),
        work_root=settings.temp_dir,
        poll_timeout_seconds=settings.poll_timeout_seconds,
        deps=build_deps(settings),
        reconcile_interval_seconds=settings.reconcile_interval_seconds,
    )

    def _stop(signum: int, _frame: FrameType | None) -> None:
        log.info("received signal %s; finishing current job", signum)
        runner.stop_event.set()

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    runner.run_forever()


if __name__ == "__main__":
    main()
