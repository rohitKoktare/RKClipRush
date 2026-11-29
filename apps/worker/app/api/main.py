"""Worker HTTP API.

    uvicorn app.api.main:app_factory --factory --host 0.0.0.0 --port 8000

  GET  /health          liveness (no dependencies checked)
  GET  /ready           readiness: Redis, Supabase config, FFmpeg
  POST /jobs            enqueue a job                  (Bearer WORKER_API_SECRET)
  GET  /jobs/{job_id}   job status from Redis          (Bearer WORKER_API_SECRET)
  GET  /capabilities    optional features configured    (Bearer WORKER_API_SECRET)
  POST /youtube/connections                   finish Google OAuth, store channel (Bearer)
  POST /youtube/connections/{id}/disconnect   revoke and delete stored tokens     (Bearer)

Only the Next.js server calls the authenticated endpoints. Never expose the
secret to the browser.
"""

# No `from __future__ import annotations`: FastAPI must resolve the
# Annotated[..., Depends(local_fn)] hints at runtime, and they reference
# closures inside create_app().
import hmac
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from redis import Redis
from redis.exceptions import RedisError

from app import __version__
from app.api.schemas import (
    CapabilitiesResponse,
    ComponentStatus,
    ConnectYouTubeRequest,
    ConnectYouTubeResponse,
    DisconnectYouTubeRequest,
    EnqueueJobRequest,
    EnqueueJobResponse,
    JobStatusResponse,
    ReadinessResponse,
    ScriptWriterCapability,
)
from app.config import Settings, get_settings
from app.jobs.deps import Deps, build_deps
from app.jobs.errors import JobError, RetryableJobError
from app.jobs.handlers import HANDLERS
from app.logging_setup import configure_logging
from app.media.ffmpeg import detect_media_tools
from app.queue.redis_queue import RedisJobQueue
from app.runner import build_queue
from app.youtube.connections import ConnectError, connect_channel, disconnect_channel

log = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None, redis: Redis | None = None, deps: Deps | None = None
) -> FastAPI:
    settings = settings or get_settings()
    if settings.worker_api_secret is None:
        raise RuntimeError("WORKER_API_SECRET must be set to run the worker API")
    secret = settings.worker_api_secret.get_secret_value().encode()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.queue = build_queue(settings, redis)
        app.state.deps = deps or build_deps(settings)
        yield
        app.state.queue.redis.close()

    app = FastAPI(
        title="ClipRush Worker", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None
    )

    def get_queue(request: Request) -> RedisJobQueue:
        queue: RedisJobQueue = request.app.state.queue
        return queue

    def get_deps(request: Request) -> Deps:
        d: Deps = request.app.state.deps
        return d

    def require_secret(authorization: Annotated[str | None, Header()] = None) -> None:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(token.encode(), secret):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing bearer token")

    @app.exception_handler(RedisError)
    async def redis_unavailable(_request: Request, exc: RedisError) -> JSONResponse:
        log.error("redis error: %s", exc)
        return JSONResponse({"detail": "Queue unavailable"}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/ready", response_model=ReadinessResponse, response_model_by_alias=True)
    def ready(queue: Annotated[RedisJobQueue, Depends(get_queue)]) -> JSONResponse:
        try:
            queue.redis.ping()
            redis_status = ComponentStatus(status="ok")
            queue_stats: dict[str, int] | None = queue.stats()
        except RedisError as exc:
            redis_status = ComponentStatus(status="down", detail=type(exc).__name__)
            queue_stats = None

        tools = detect_media_tools(settings.ffmpeg_path, settings.ffprobe_path)
        body = ReadinessResponse(
            status="ok" if redis_status.status == "ok" else "degraded",
            redis=redis_status,
            supabase=ComponentStatus(status="ok" if settings.supabase_configured else "unconfigured"),
            ffmpeg=ComponentStatus(
                status="ok" if tools["ffmpeg"].available else "missing", detail=tools["ffmpeg"].version
            ),
            ffprobe=ComponentStatus(
                status="ok" if tools["ffprobe"].available else "missing", detail=tools["ffprobe"].version
            ),
            # Configuration only: live calls would spend API quota.
            youtube_data_api=ComponentStatus(status="ok" if settings.youtube_api_key else "unconfigured"),
            google_oauth=ComponentStatus(status="ok" if settings.google_oauth_configured else "unconfigured"),
            queue=queue_stats,
        )
        code = status.HTTP_200_OK if body.status == "ok" else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(body.model_dump(by_alias=True), status_code=code)

    @app.post(
        "/jobs",
        status_code=status.HTTP_202_ACCEPTED,
        response_model=EnqueueJobResponse,
        response_model_by_alias=True,
        dependencies=[Depends(require_secret)],
    )
    def enqueue(
        body: EnqueueJobRequest, queue: Annotated[RedisJobQueue, Depends(get_queue)]
    ) -> EnqueueJobResponse:
        if body.type not in HANDLERS:
            raise HTTPException(
                status.HTTP_501_NOT_IMPLEMENTED, f"Job type '{body.type.value}' is not implemented yet"
            )
        result = queue.enqueue(
            job_id=str(body.job_id),
            job_type=body.type,
            idempotency_key=body.idempotency_key,
            payload=body.payload,
            max_attempts=body.max_attempts,
        )
        return EnqueueJobResponse(job_id=result.job_id, duplicate=result.duplicate)

    @app.get(
        "/capabilities",
        response_model=CapabilitiesResponse,
        response_model_by_alias=True,
        dependencies=[Depends(require_secret)],
    )
    def capabilities(d: Annotated[Deps, Depends(get_deps)]) -> CapabilitiesResponse:
        """Optional features and whether they are configured, so the web app can explain what's off."""
        writer = d.script_writer
        return CapabilitiesResponse(
            script_writer=ScriptWriterCapability(
                available=writer is not None,
                provider=writer.provider if writer else None,
                model=writer.model if writer else None,
                paid=writer is not None and writer.provider == "anthropic",
            )
        )

    @app.get(
        "/jobs/{job_id}",
        response_model=JobStatusResponse,
        response_model_by_alias=True,
        dependencies=[Depends(require_secret)],
    )
    def job_status(job_id: str, queue: Annotated[RedisJobQueue, Depends(get_queue)]) -> JobStatusResponse:
        job = queue.get(job_id)
        if job is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
        return JobStatusResponse(
            job_id=job.id,
            type=job.type,
            status=job.status,
            progress=job.progress,
            stage=job.stage,
            attempts=job.attempts,
            max_attempts=job.max_attempts,
            error_code=job.error_code,
            error_message=job.error_message,
        )

    def _job_error_to_http(exc: JobError) -> HTTPException:
        if exc.code == "not_configured":
            return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))
        if isinstance(exc, RetryableJobError):
            return HTTPException(
                status.HTTP_502_BAD_GATEWAY, "Google or the database is unavailable. Try again."
            )
        return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))

    @app.post(
        "/youtube/connections",
        response_model=ConnectYouTubeResponse,
        response_model_by_alias=True,
        dependencies=[Depends(require_secret)],
    )
    def connect_youtube(
        body: ConnectYouTubeRequest, d: Annotated[Deps, Depends(get_deps)]
    ) -> ConnectYouTubeResponse:
        try:
            result = connect_channel(
                d,
                code=body.code,
                code_verifier=body.code_verifier,
                redirect_uri=body.redirect_uri,
                organization_id=str(body.organization_id),
                user_id=str(body.user_id),
            )
        except ConnectError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        except JobError as exc:
            log.warning("youtube connect failed: %s", exc)
            raise _job_error_to_http(exc) from exc
        return ConnectYouTubeResponse(
            connection_id=result.connection_id,
            channel_id=result.channel_id,
            channel_title=result.channel_title,
            linked_projects=result.linked_projects,
        )

    @app.post(
        "/youtube/connections/{connection_id}/disconnect",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(require_secret)],
    )
    def disconnect_youtube(
        connection_id: UUID, body: DisconnectYouTubeRequest, d: Annotated[Deps, Depends(get_deps)]
    ) -> None:
        try:
            found = disconnect_channel(
                d, connection_id=str(connection_id), organization_id=str(body.organization_id)
            )
        except JobError as exc:
            raise _job_error_to_http(exc) from exc
        if not found:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Connection not found")

    return app


def app_factory() -> FastAPI:
    """Entry point for `uvicorn app.api.main:app_factory --factory`."""
    settings = get_settings()
    configure_logging(settings.log_level)
    return create_app(settings)
