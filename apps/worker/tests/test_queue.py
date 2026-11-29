from __future__ import annotations

import pytest

from app.domain.enums import JobStatus, JobType
from app.queue.redis_queue import RedisJobQueue

from .conftest import FakeClock

JOB = "11111111-1111-4111-8111-111111111111"


def test_enqueue_and_claim(queue: RedisJobQueue) -> None:
    result = queue.enqueue(JOB, JobType.DIAGNOSTIC, "k1", {"a": 1})
    assert result.duplicate is False

    job = queue.claim(timeout_seconds=1)
    assert job is not None
    assert job.id == JOB
    assert job.status is JobStatus.RUNNING
    assert job.attempts == 1
    assert job.payload == {"a": 1}
    assert queue.stats() == {"ready": 0, "processing": 1, "delayed": 0, "dead": 0}


def test_idempotency_key_prevents_duplicates(queue: RedisJobQueue) -> None:
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "same-key")
    again = queue.enqueue("22222222-2222-4222-8222-222222222222", JobType.DIAGNOSTIC, "same-key")
    assert again.duplicate is True
    assert again.job_id == JOB
    assert queue.stats()["ready"] == 1


def test_same_job_id_is_not_enqueued_twice(queue: RedisJobQueue) -> None:
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "k1")
    assert queue.enqueue(JOB, JobType.DIAGNOSTIC, "k2").duplicate is True
    assert queue.stats()["ready"] == 1


def test_claim_returns_none_when_empty(queue: RedisJobQueue) -> None:
    assert queue.claim(timeout_seconds=1) is None


def test_complete(queue: RedisJobQueue) -> None:
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "k1")
    queue.claim(1)
    queue.complete(JOB, {"ok": True})
    job = queue.get(JOB)
    assert job is not None
    assert job.status is JobStatus.SUCCEEDED
    assert job.progress == 100
    assert job.result == {"ok": True}
    assert queue.stats()["processing"] == 0


def test_retry_with_exponential_backoff_then_dead_letter(queue: RedisJobQueue, clock: FakeClock) -> None:
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "k1", max_attempts=3)

    # Attempt 1 fails -> retry after 10 s
    queue.claim(1)
    assert queue.fail(JOB, "boom", "first") is JobStatus.QUEUED
    assert queue.claim(1) is None, "not due yet"
    clock.advance(10)
    assert queue.claim(1) is not None

    # Attempt 2 fails -> retry after 20 s
    assert queue.fail(JOB, "boom", "second") is JobStatus.QUEUED
    clock.advance(19)
    assert queue.claim(1) is None
    clock.advance(1)
    job = queue.claim(1)
    assert job is not None and job.attempts == 3

    # Attempt 3 fails -> no attempts left
    assert queue.fail(JOB, "boom", "third") is JobStatus.FAILED
    final = queue.get(JOB)
    assert final is not None
    assert final.status is JobStatus.FAILED
    assert final.error_message == "third"
    assert queue.stats() == {"ready": 0, "processing": 0, "delayed": 0, "dead": 1}


def test_permanent_failure_skips_retries(queue: RedisJobQueue) -> None:
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "k1", max_attempts=5)
    queue.claim(1)
    assert queue.fail(JOB, "bad_input", "nope", retryable=False) is JobStatus.FAILED
    assert queue.stats()["dead"] == 1


def test_backoff_is_capped(queue: RedisJobQueue) -> None:
    assert queue.backoff_seconds(1) == 10
    assert queue.backoff_seconds(2) == 20
    assert queue.backoff_seconds(10) == 60


def test_stale_lease_is_recovered(queue: RedisJobQueue, clock: FakeClock) -> None:
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "k1")
    queue.claim(1)
    # Simulate a crashed worker: the lease key expires.
    queue.redis.delete(queue.lease_key(JOB))
    assert queue.recover_stale() == [JOB]
    job = queue.get(JOB)
    assert job is not None
    assert job.status is JobStatus.QUEUED
    assert job.error_code == "lease_expired"
    clock.advance(10)
    assert queue.claim(1) is not None


def test_live_lease_is_not_recovered(queue: RedisJobQueue) -> None:
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "k1")
    queue.claim(1)
    assert queue.recover_stale() == []


def test_progress_is_clamped(queue: RedisJobQueue) -> None:
    queue.enqueue(JOB, JobType.DIAGNOSTIC, "k1")
    queue.claim(1)
    queue.set_progress(JOB, 150, "almost")
    job = queue.get(JOB)
    assert job is not None and job.progress == 100 and job.stage == "almost"


def test_invalid_max_attempts(queue: RedisJobQueue) -> None:
    with pytest.raises(ValueError):
        queue.enqueue(JOB, JobType.DIAGNOSTIC, "k1", max_attempts=0)
