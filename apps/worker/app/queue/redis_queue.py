"""A small reliable job queue on Redis.

Why not RQ/Celery? RQ forks per job (no native Windows support) and Celery is
heavy for one queue. The semantics we need fit in one module:

  ready      LIST  job ids waiting to run
  processing LIST  job ids claimed by a worker (moved atomically with BLMOVE)
  delayed    ZSET  job ids waiting for a retry, scored by ready-at time
  dead       LIST  job ids that exhausted their attempts
  job:{id}   HASH  type, payload, attempts, status, progress, error...
  lease:{id} STR   exists while a worker holds the job; TTL = visibility timeout
  idem:{key} STR   idempotency key -> job id

Delivery is at-least-once: if a worker dies mid-job its lease expires and
`recover_stale` re-queues the job, so handlers must be idempotent.

Postgres (processing_jobs) is the durable record for users. Redis job hashes
are operational state and expire after `result_ttl_seconds`.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from redis import Redis

from app.domain.enums import JobStatus, JobType

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class JobRecord:
    id: str
    type: JobType
    payload: dict[str, Any]
    idempotency_key: str
    attempts: int
    max_attempts: int
    status: JobStatus
    progress: int
    stage: str | None
    error_code: str | None
    error_message: str | None
    result: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class EnqueueResult:
    job_id: str
    duplicate: bool


@dataclass(slots=True)
class QueueConfig:
    prefix: str = "cliprush"
    lease_seconds: int = 300
    retry_base_seconds: float = 10.0
    retry_max_seconds: float = 600.0
    idempotency_ttl_seconds: int = 7 * 24 * 3600
    result_ttl_seconds: int = 7 * 24 * 3600


@dataclass
class RedisJobQueue:
    redis: Redis
    config: QueueConfig = field(default_factory=QueueConfig)
    clock: Callable[[], float] = time.time

    # -- keys ---------------------------------------------------------------
    def _k(self, *parts: str) -> str:
        return ":".join((self.config.prefix, *parts))

    @property
    def ready_key(self) -> str:
        return self._k("q", "ready")

    @property
    def processing_key(self) -> str:
        return self._k("q", "processing")

    @property
    def delayed_key(self) -> str:
        return self._k("q", "delayed")

    @property
    def dead_key(self) -> str:
        return self._k("q", "dead")

    def job_key(self, job_id: str) -> str:
        return self._k("job", job_id)

    def lease_key(self, job_id: str) -> str:
        return self._k("lease", job_id)

    def idem_key(self, key: str) -> str:
        return self._k("idem", key)

    # -- producer -----------------------------------------------------------
    def enqueue(
        self,
        job_id: str,
        job_type: JobType,
        idempotency_key: str,
        payload: dict[str, Any] | None = None,
        max_attempts: int = 3,
    ) -> EnqueueResult:
        """Adds a job unless the idempotency key (or job id) was seen before."""
        if not 1 <= max_attempts <= 10:
            raise ValueError("max_attempts must be between 1 and 10")

        claimed = self.redis.set(
            self.idem_key(idempotency_key), job_id, nx=True, ex=self.config.idempotency_ttl_seconds
        )
        if not claimed:
            existing = cast(bytes | None, self.redis.get(self.idem_key(idempotency_key)))
            return EnqueueResult(job_id=existing.decode() if existing else job_id, duplicate=True)
        if self.redis.exists(self.job_key(job_id)):
            return EnqueueResult(job_id=job_id, duplicate=True)

        now = self.clock()
        pipe = self.redis.pipeline(transaction=True)
        pipe.hset(
            self.job_key(job_id),
            mapping={
                "id": job_id,
                "type": job_type.value,
                "payload": json.dumps(payload or {}),
                "idempotency_key": idempotency_key,
                "attempts": 0,
                "max_attempts": max_attempts,
                "status": JobStatus.QUEUED.value,
                "progress": 0,
                "enqueued_at": now,
                "updated_at": now,
            },
        )
        pipe.lpush(self.ready_key, job_id)
        pipe.execute()
        log.info("job enqueued", extra={"job_id": job_id, "job_type": job_type.value})
        return EnqueueResult(job_id=job_id, duplicate=False)

    # -- consumer -----------------------------------------------------------
    def promote_due(self) -> int:
        """Moves retries whose delay has elapsed back to the ready list."""
        due = cast(
            list[bytes], self.redis.zrangebyscore(self.delayed_key, "-inf", self.clock(), start=0, num=100)
        )
        moved = 0
        for raw in due:
            # ZREM arbitrates between concurrent workers: only one gets 1.
            if self.redis.zrem(self.delayed_key, raw):
                self.redis.lpush(self.ready_key, raw)
                moved += 1
        return moved

    def claim(self, timeout_seconds: int = 5) -> JobRecord | None:
        """Blocks up to `timeout_seconds` for a job, then leases it to this worker."""
        self.promote_due()
        raw = cast(
            bytes | None,
            self.redis.blmove(self.ready_key, self.processing_key, timeout_seconds, "RIGHT", "LEFT"),
        )
        if raw is None:
            return None
        job_id = raw.decode()
        if not self.redis.exists(self.job_key(job_id)):
            # Hash expired or was deleted; drop the orphaned id.
            self.redis.lrem(self.processing_key, 1, job_id)
            log.warning("dropped orphaned job id", extra={"job_id": job_id})
            return None

        now = self.clock()
        pipe = self.redis.pipeline(transaction=True)
        pipe.set(self.lease_key(job_id), "1", ex=self.config.lease_seconds)
        pipe.hincrby(self.job_key(job_id), "attempts", 1)
        pipe.hset(
            self.job_key(job_id),
            mapping={"status": JobStatus.RUNNING.value, "started_at": now, "updated_at": now, "stage": ""},
        )
        pipe.execute()
        return self.get(job_id)

    def heartbeat(self, job_id: str) -> None:
        self.redis.expire(self.lease_key(job_id), self.config.lease_seconds)

    def set_progress(self, job_id: str, progress: int, stage: str | None = None) -> None:
        progress = max(0, min(100, int(progress)))
        mapping: dict[str, Any] = {"progress": progress, "updated_at": self.clock()}
        if stage is not None:
            mapping["stage"] = stage
        self.redis.hset(self.job_key(job_id), mapping=mapping)
        self.heartbeat(job_id)

    def complete(self, job_id: str, result: dict[str, Any] | None = None) -> None:
        now = self.clock()
        pipe = self.redis.pipeline(transaction=True)
        pipe.hset(
            self.job_key(job_id),
            mapping={
                "status": JobStatus.SUCCEEDED.value,
                "progress": 100,
                "stage": "Done",
                "result": json.dumps(result or {}),
                "error_code": "",
                "error_message": "",
                "finished_at": now,
                "updated_at": now,
            },
        )
        pipe.expire(self.job_key(job_id), self.config.result_ttl_seconds)
        pipe.lrem(self.processing_key, 1, job_id)
        pipe.delete(self.lease_key(job_id))
        pipe.execute()

    def backoff_seconds(self, attempts: int) -> float:
        delay = self.config.retry_base_seconds * (2 ** max(0, attempts - 1))
        return float(min(delay, self.config.retry_max_seconds))

    def fail(self, job_id: str, error_code: str, error_message: str, *, retryable: bool = True) -> JobStatus:
        """Records a failure. Re-queues with backoff if attempts remain, else dead-letters."""
        job = self.get(job_id)
        if job is None:
            self.redis.lrem(self.processing_key, 1, job_id)
            return JobStatus.FAILED

        now = self.clock()
        will_retry = retryable and job.attempts < job.max_attempts
        pipe = self.redis.pipeline(transaction=True)
        pipe.lrem(self.processing_key, 1, job_id)
        pipe.delete(self.lease_key(job_id))
        mapping: dict[str, Any] = {
            "error_code": error_code,
            "error_message": error_message[:2000],
            "updated_at": now,
        }
        if will_retry:
            mapping["status"] = JobStatus.QUEUED.value
            pipe.zadd(self.delayed_key, {job_id: now + self.backoff_seconds(job.attempts)})
        else:
            mapping["status"] = JobStatus.FAILED.value
            mapping["finished_at"] = now
            pipe.lpush(self.dead_key, job_id)
            pipe.expire(self.job_key(job_id), self.config.result_ttl_seconds)
        pipe.hset(self.job_key(job_id), mapping=mapping)
        pipe.execute()
        return JobStatus.QUEUED if will_retry else JobStatus.FAILED

    def recover_stale(self) -> list[str]:
        """Re-queues jobs whose worker stopped heartbeating (lease expired)."""
        recovered: list[str] = []
        for raw in cast(list[bytes], self.redis.lrange(self.processing_key, 0, -1)):
            job_id = raw.decode()
            if not self.redis.exists(self.lease_key(job_id)):
                self.fail(job_id, "lease_expired", "Worker stopped responding while running this job.")
                recovered.append(job_id)
        if recovered:
            log.warning("recovered stale jobs", extra={"job_id": ",".join(recovered)})
        return recovered

    # -- inspection ---------------------------------------------------------
    def get(self, job_id: str) -> JobRecord | None:
        data = cast(dict[bytes, bytes], self.redis.hgetall(self.job_key(job_id)))
        if not data:
            return None
        d = {k.decode(): v.decode() for k, v in data.items()}
        result = d.get("result")
        return JobRecord(
            id=d["id"],
            type=JobType(d["type"]),
            payload=json.loads(d.get("payload") or "{}"),
            idempotency_key=d.get("idempotency_key", ""),
            attempts=int(d.get("attempts", 0)),
            max_attempts=int(d.get("max_attempts", 1)),
            status=JobStatus(d["status"]),
            progress=int(d.get("progress", 0)),
            stage=d.get("stage") or None,
            error_code=d.get("error_code") or None,
            error_message=d.get("error_message") or None,
            result=json.loads(result) if result else None,
        )

    def stats(self) -> dict[str, int]:
        return {
            "ready": int(cast(int, self.redis.llen(self.ready_key))),
            "processing": int(cast(int, self.redis.llen(self.processing_key))),
            "delayed": int(cast(int, self.redis.zcard(self.delayed_key))),
            "dead": int(cast(int, self.redis.llen(self.dead_key))),
        }
