"""Errors handlers raise to control retry behaviour."""

from __future__ import annotations


class JobError(Exception):
    """Base class. `code` is stored on the job and shown to users."""

    code = "job_error"
    retryable = True

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


class RetryableJobError(JobError):
    """Transient problem (network, rate limit). The job will be retried with backoff."""

    code = "retryable_error"
    retryable = True


class PermanentJobError(JobError):
    """Retrying cannot help (bad input, unsupported file). Fails immediately."""

    code = "permanent_error"
    retryable = False
