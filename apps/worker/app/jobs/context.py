"""Per-job runtime context: progress reporting and a private temp directory."""

from __future__ import annotations

import logging
import shutil
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from app.jobs.deps import Deps
from app.queue.redis_queue import JobRecord

log = logging.getLogger(__name__)

ProgressReporter = Callable[[int, str | None], None]


@dataclass(frozen=True, slots=True)
class JobContext:
    job: JobRecord
    work_dir: Path
    report: ProgressReporter
    deps: Deps

    def progress(self, percent: int, stage: str | None = None) -> None:
        self.report(percent, stage)


@contextmanager
def job_work_dir(base: Path, job_id: str) -> Iterator[Path]:
    """Creates a temp dir for one job and always removes it afterwards."""
    base.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix=f"job-{job_id}-", dir=base))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def cleanup_stale_work_dirs(base: Path, max_age_hours: float, now: float | None = None) -> list[Path]:
    """Removes job dirs left behind by crashed workers. Runs at worker start-up."""
    if not base.exists():
        return []
    cutoff = (now if now is not None else time.time()) - max_age_hours * 3600
    removed: list[Path] = []
    for entry in base.iterdir():
        if entry.is_dir() and entry.name.startswith("job-") and entry.stat().st_mtime < cutoff:
            shutil.rmtree(entry, ignore_errors=True)
            removed.append(entry)
    if removed:
        log.info("removed %d stale job directories", len(removed))
    return removed
