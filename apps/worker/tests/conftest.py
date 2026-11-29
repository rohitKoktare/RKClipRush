from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import fakeredis
import pytest

from app.queue.redis_queue import QueueConfig, RedisJobQueue

REPO_ROOT = Path(__file__).resolve().parents[3]
FFMPEG = os.environ.get("CLIPRUSH_TEST_FFMPEG") or shutil.which("ffmpeg")
FFPROBE = os.environ.get("CLIPRUSH_TEST_FFPROBE") or shutil.which("ffprobe")


class FakeClock:
    def __init__(self, start: float = 1_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never read the developer's real .env or environment."""
    from app.config import Settings, get_settings

    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for key in list(__import__("os").environ):
        if key.startswith(
            (
                "SUPABASE_",
                "YOUTUBE_",
                "GOOGLE_",
                "TOKEN_",
                "WORKER_",
                "REDIS_",
                "FFMPEG_",
                "FFPROBE_",
                "WHISPER_",
                "DISCOVERY_",
                "CAPTION_",
            )
        ):
            monkeypatch.delenv(key)
    get_settings.cache_clear()


@pytest.fixture
def redis() -> Iterator[fakeredis.FakeRedis]:
    client = fakeredis.FakeRedis()
    yield client
    client.flushall()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def queue(redis: fakeredis.FakeRedis, clock: FakeClock) -> RedisJobQueue:
    return RedisJobQueue(
        redis=redis,
        config=QueueConfig(prefix="test", lease_seconds=30, retry_base_seconds=10, retry_max_seconds=60),
        clock=clock,
    )


# A 6 s 1280x720 30 fps H.264 video with a 440 Hz tone, shared by the media tests.
@pytest.fixture(scope="session")
def source_mp4(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not FFMPEG:
        pytest.skip("ffmpeg not installed")
    path = tmp_path_factory.mktemp("media") / "source.mp4"
    subprocess.run(  # noqa: S603
        [
            FFMPEG,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1280x720:rate=30:duration=6",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=6",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            "-y",
            str(path),
        ],
        check=True,
    )
    return path
