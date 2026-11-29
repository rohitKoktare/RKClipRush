from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.domain.enums import JobType
from app.jobs.deps import Deps
from app.queue.redis_queue import RedisJobQueue
from app.runner import JobRunner

from .fakes import ORG, PROJECT, FakeRepo

JOB = "55555555-5555-4555-8555-555555555555"


def row(**overrides: object) -> dict:
    return {
        "id": JOB,
        "organization_id": ORG,
        "project_id": PROJECT,
        "type": "metadata_fetch",
        "idempotency_key": "metadata_fetch:p:1",
        "payload": {},
        "max_attempts": 3,
        **overrides,
    }


def runner(queue: RedisJobQueue, repo: FakeRepo, tmp_path: Path) -> JobRunner:
    return JobRunner(
        queue=queue, sink=_NullSink(), work_root=tmp_path, deps=Deps(settings=Settings(), repo=repo)
    )


class _NullSink:
    def update(self, job_id: str, fields: dict) -> None:
        return None


def test_reconcile_enqueues_stuck_rows_with_project_payload(queue: RedisJobQueue, tmp_path: Path) -> None:
    repo = FakeRepo(queued_jobs=[row()])
    assert runner(queue, repo, tmp_path).reconcile() == 1
    job = queue.get(JOB)
    assert job is not None
    assert job.type is JobType.METADATA_FETCH
    assert job.payload == {"projectId": PROJECT}
    # Idempotency keys are namespaced by organization (DB uniqueness is per org).
    assert job.idempotency_key == f"{ORG}:metadata_fetch:p:1"


def test_reconcile_is_idempotent(queue: RedisJobQueue, tmp_path: Path) -> None:
    r = runner(queue, FakeRepo(queued_jobs=[row()]), tmp_path)
    r.reconcile()
    assert r.reconcile() == 0
    assert queue.stats()["ready"] == 1


def test_reconcile_skips_types_without_handlers(queue: RedisJobQueue, tmp_path: Path) -> None:
    repo = FakeRepo(queued_jobs=[row(type="export_bundle"), row(id="x", type="not_a_type")])
    assert runner(queue, repo, tmp_path).reconcile() == 0


def test_reconcile_without_supabase_is_a_no_op(queue: RedisJobQueue, tmp_path: Path) -> None:
    r = JobRunner(queue=queue, sink=_NullSink(), work_root=tmp_path, deps=Deps(settings=Settings()))
    assert r.reconcile() == 0
