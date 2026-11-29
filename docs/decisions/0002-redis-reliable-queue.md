# ADR 0002: Small reliable Redis queue instead of RQ/Celery/BullMQ

**Status:** Accepted (2026-11-28)

**Context.** Jobs need status, progress, retries, error tracking, idempotency and crash recovery. RQ forks per job (no native Windows support), Celery is heavy for one queue, and BullMQ is Node-only while our processing is Python.

**Decision.** About 250 lines in `app/queue/redis_queue.py`: `BLMOVE` claim into a processing list, lease keys with heartbeats, a delayed ZSET for exponential backoff, a dead-letter list, `SET NX` idempotency keys. Postgres `processing_jobs` remains the durable, user-visible record.

**Consequences.** Fully unit-tested with fakeredis and portable. Delivery is at-least-once, so handlers must be idempotent. Priorities, rate limits and scheduled jobs are not included; revisit (for example with Dramatiq or arq) if the queue needs them.
