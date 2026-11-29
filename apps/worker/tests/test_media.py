from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.captions.ass import Segment, Word
from app.config import Settings
from app.domain.enums import JobStatus, JobType
from app.jobs.context import JobContext
from app.jobs.deps import Deps
from app.jobs.errors import PermanentJobError
from app.jobs.media_jobs import caption_generate, clip_render, media_extract
from app.media import ffmpeg as media
from app.queue.redis_queue import JobRecord
from app.storage import SupabaseStorage

from .conftest import FFMPEG, FFPROBE
from .fakes import FakeRepo

needs_ffmpeg = pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="ffmpeg/ffprobe not installed")

ORG, PROJECT, SRC, CLIP, TPL = "org-1", "proj-1", "src-1", "clip-1", "tpl-1"


# -- pure planning -----------------------------------------------------------------
@pytest.mark.parametrize(
    ("size", "center", "expected"),
    [
        ((1920, 1080), 0.5, (606, 1080, 656, 0)),
        ((1920, 1080), 0.0, (606, 1080, 0, 0)),
        ((1920, 1080), 1.0, (606, 1080, 1314, 0)),
        ((1080, 1920), 0.5, (1080, 1920, 0, 0)),  # already 9:16
        ((1080, 1080), 0.5, (606, 1080, 236, 0)),
        ((720, 1600), 0.5, (720, 1280, 0, 160)),  # taller than 9:16: crop vertically
    ],
)
def test_plan_crop(size: tuple[int, int], center: float, expected: tuple[int, int, int, int]) -> None:
    assert media.plan_crop(*size, center) == expected


def test_plan_crop_clamps_the_slider_and_stays_even() -> None:
    cw, ch, x, y = media.plan_crop(1921, 1081, 5.0)
    assert all(v % 2 == 0 for v in (cw, ch, x, y)) and x + cw <= 1921


@pytest.mark.parametrize(
    ("fps", "expected"), [(None, 30), (24.0, 30), (30.0, 30), (49.9, 30), (50.0, 60), (59.94, 60)]
)
def test_output_fps_follows_the_source(fps: float | None, expected: int) -> None:
    assert media.output_fps(fps) == expected


def test_filter_modes() -> None:
    kwargs: dict[str, Any] = {
        "width": 1920,
        "height": 1080,
        "center_x": 0.5,
        "fps": 30,
        "ass_name": None,
        "fonts_dir": None,
    }
    fill = media.build_video_filter(mode="fill", **kwargs)
    assert fill.startswith("[0:v]crop=606:1080:656:0,scale=1080:1920") and fill.endswith("format=yuv420p[v]")
    fit = media.build_video_filter(mode="fit", **kwargs)
    assert "boxblur" in fit and "overlay=(W-w)/2:(H-h)/2" in fit
    with_subs = media.build_video_filter(
        mode="fill", **{**kwargs, "ass_name": "captions.ass", "fonts_dir": "C:/f"}
    )
    assert "subtitles=filename=captions.ass:fontsdir=C" in with_subs
    with pytest.raises(ValueError):
        media.build_video_filter(mode="stretch", **kwargs)


def test_parse_probe() -> None:
    data = {
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "60000/1001",
            },
            {"codec_type": "audio", "codec_name": "aac"},
        ],
        "format": {"duration": "123.456"},
    }
    info = media.parse_probe(data)
    assert (info.width, info.height, info.video_codec, info.audio_codec) == (1920, 1080, "h264", "aac")
    assert info.fps == pytest.approx(59.94, abs=0.01) and info.duration_seconds == 123.456 and info.has_video


def test_parse_probe_audio_only_and_garbage() -> None:
    assert not media.parse_probe(
        {"streams": [{"codec_type": "audio"}], "format": {"duration": "5"}}
    ).has_video
    assert media.parse_probe({}).duration_seconds == 0.0
    assert media.parse_probe({"format": {"duration": "nan"}}).duration_seconds == 0.0


# -- storage -----------------------------------------------------------------------
def storage_with(handler: Any) -> SupabaseStorage:
    return SupabaseStorage(
        "http://x.local", "sb_secret_abc", httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_signed_url_is_requested_and_made_absolute() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"signedURL": "/object/sign/source-videos/o/p/v.mp4?token=t"})

    url = storage_with(handler).signed_url("source-videos", "o/p/v.mp4", 600)
    assert url == "http://x.local/storage/v1/object/sign/source-videos/o/p/v.mp4?token=t"
    assert json.loads(seen[0].content) == {"expiresIn": 600} and seen[0].headers["apikey"] == "sb_secret_abc"


@pytest.mark.parametrize("path", ["/abs/x.mp4", "a/../b.mp4", "a\\b.mp4"])
def test_storage_rejects_path_traversal(path: str) -> None:
    with pytest.raises(PermanentJobError):
        storage_with(lambda _r: httpx.Response(200, json={"signedURL": "/x"})).signed_url("b", path)


def test_storage_error_mapping_and_upload(tmp_path: Path) -> None:
    from app.jobs.errors import RetryableJobError

    with pytest.raises(PermanentJobError) as exc:
        storage_with(lambda _r: httpx.Response(404)).signed_url("b", "p")
    assert exc.value.code == "source_missing"
    with pytest.raises(RetryableJobError):
        storage_with(lambda _r: httpx.Response(503)).signed_url("b", "p")

    uploaded: list[httpx.Request] = []

    def ok(request: httpx.Request) -> httpx.Response:
        uploaded.append(request)
        return httpx.Response(200, json={})

    f = tmp_path / "clip.mp4"
    f.write_bytes(b"video-bytes")
    storage_with(ok).upload("clip-renders", "o/p/c.mp4", f)
    assert uploaded[0].url.path == "/storage/v1/object/clip-renders/o/p/c.mp4"
    assert uploaded[0].headers["x-upsert"] == "true" and uploaded[0].headers["content-type"] == "video/mp4"
    assert uploaded[0].content == b"video-bytes"


# -- real ffmpeg -------------------------------------------------------------------
class LocalStorage:
    """Serves the test file as the 'signed URL' and records uploads."""

    def __init__(self, source: Path, files: dict[str, Path] | None = None) -> None:
        self.source = source
        self.files = files or {}  # other stored files by path, e.g. music
        self.uploads: dict[str, bytes] = {}

    def signed_url(self, bucket: str, path: str, expires_seconds: int = 3600) -> str:
        return str(self.files.get(path, self.source))

    def upload(self, bucket: str, path: str, file: Path, content_type: str | None = None) -> None:
        self.uploads[f"{bucket}/{path}"] = file.read_bytes()

    def download(self, bucket: str, path: str, dest: Path) -> None:
        dest.write_bytes(self.files.get(path, self.source).read_bytes())


class FakeTranscriber:
    def transcribe(self, wav: Path, language: str | None = None) -> list[Segment]:
        assert wav.exists() and wav.stat().st_size > 1000  # real audio was extracted
        return [
            Segment(
                0.2,
                2.0,
                "hello brave new world",
                (
                    Word("hello", 0.2, 0.7),
                    Word("brave", 0.7, 1.2),
                    Word("new", 1.2, 1.5),
                    Word("world", 1.5, 2.0),
                ),
            )
        ]


def make_ctx(repo: FakeRepo, storage: LocalStorage, work: Path, payload: dict[str, Any]) -> JobContext:
    deps = Deps(
        settings=Settings(ffmpeg_path=FFMPEG, ffprobe_path=FFPROBE),
        repo=repo,
        storage=storage,
        transcriber=FakeTranscriber(),
    )
    job = JobRecord("job", JobType.CLIP_RENDER, payload, "k", 1, 3, JobStatus.RUNNING, 0, None, None, None)
    return JobContext(job=job, work_dir=work, report=lambda _p, _s: None, deps=deps)


def make_repo(**clip_overrides: Any) -> FakeRepo:
    return FakeRepo(
        sources={
            SRC: {
                "id": SRC,
                "organization_id": ORG,
                "project_id": PROJECT,
                "status": "uploaded",
                "storage_bucket": "source-videos",
                "storage_path": "o/p/v.mp4",
                "audio_codec": "aac",
            }
        },
        clips={
            CLIP: {
                "id": CLIP,
                "organization_id": ORG,
                "project_id": PROJECT,
                "source_video_id": SRC,
                "start_seconds": 1.0,
                "end_seconds": 5.0,
                "target_duration": 15,
                "caption_template_id": TPL,
                "caption_style": {},
                "crop": {"mode": "fill", "centerX": 0.5},
                "status": "draft",
                **clip_overrides,
            }
        },
        templates={
            TPL: {"fontFamily": "Arial", "fontSize": 80, "animation": "karaoke", "position": "bottom"}
        },
    )


def probe_out(path: Path) -> dict[str, Any]:
    assert FFPROBE
    out = subprocess.run(  # noqa: S603 - test helper, fixed binary
        [FFPROBE, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(out)


@needs_ffmpeg
def test_media_extract_probes_a_real_file(source_mp4: Path, tmp_path: Path) -> None:
    repo = make_repo()
    result = media_extract(make_ctx(repo, LocalStorage(source_mp4), tmp_path, {"sourceVideoId": SRC}))
    src = repo.sources[SRC]
    assert src["status"] == "ready" and (src["width"], src["height"]) == (1280, 720) and src["fps"] == 30.0
    assert (
        src["video_codec"] == "h264" and src["audio_codec"] == "aac" and 5.5 < src["duration_seconds"] < 6.5
    )
    assert result["hasAudio"] is True


@needs_ffmpeg
def test_media_extract_marks_non_video_files_failed(tmp_path: Path) -> None:
    junk = tmp_path / "notes.mp4"
    junk.write_text("this is not a video")
    repo = make_repo()
    with pytest.raises(PermanentJobError):
        media_extract(make_ctx(repo, LocalStorage(junk), tmp_path, {"sourceVideoId": SRC}))
    assert repo.sources[SRC]["status"] == "failed" and repo.sources[SRC]["error_message"]


@needs_ffmpeg
def test_caption_generate_stores_word_timed_segments(source_mp4: Path, tmp_path: Path) -> None:
    repo = make_repo()
    repo.sources[SRC].update(status="ready", duration_seconds=6.0)
    result = caption_generate(make_ctx(repo, LocalStorage(source_mp4), tmp_path, {"clipId": CLIP}))
    assert result == {"segments": 1, "words": 4, "speechFound": True}
    row = repo.captions[CLIP][0]
    assert row["organization_id"] == ORG and row["segment_index"] == 0 and row["source"] == "transcription"
    assert [w["word"] for w in row["words"]] == ["hello", "brave", "new", "world"]
    assert all(0 <= w["start"] < w["end"] <= 4.2 for w in row["words"])  # relative to the clip start


@needs_ffmpeg
@pytest.mark.parametrize("mode", ["fill", "balanced", "fit"])
def test_clip_render_makes_a_1080x1920_h264_short(mode: str, source_mp4: Path, tmp_path: Path) -> None:
    repo = make_repo(crop={"mode": mode, "centerX": 0.3})
    repo.sources[SRC].update(status="ready", duration_seconds=6.0, width=1280, height=720, fps=30.0)
    repo.captions[CLIP] = [
        {
            "segment_index": 0,
            "start_seconds": 0.2,
            "end_seconds": 2.0,
            "text": "hello brave new world",
            "words": [
                {"word": "hello", "start": 0.2, "end": 0.7},
                {"word": "brave", "start": 0.7, "end": 1.2},
                {"word": "new", "start": 1.2, "end": 1.5},
                {"word": "world", "start": 1.5, "end": 2.0},
            ],
        }
    ]
    storage = LocalStorage(source_mp4)

    result = clip_render(make_ctx(repo, storage, tmp_path, {"clipId": CLIP}))

    clip = repo.clips[CLIP]
    assert clip["status"] == "rendered" and clip["output_fps"] == 30 and clip["error_message"] is None
    assert clip["storage_path"] == f"{ORG}/{PROJECT}/{CLIP}.mp4" and clip["thumbnail_path"].endswith(".jpg")
    assert set(storage.uploads) == {
        f"clip-renders/{ORG}/{PROJECT}/{CLIP}.mp4",
        f"clip-renders/{ORG}/{PROJECT}/{CLIP}.jpg",
    }
    assert result["mode"] == mode and result["captionSegments"] == 1

    out = tmp_path / "out.mp4"
    out.write_bytes(storage.uploads[f"clip-renders/{ORG}/{PROJECT}/{CLIP}.mp4"])
    info = probe_out(out)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"], video["codec_name"], video["pix_fmt"]) == (
        1080,
        1920,
        "h264",
        "yuv420p",
    )
    assert video["avg_frame_rate"] == "30/1"
    assert any(s["codec_type"] == "audio" and s["codec_name"] == "aac" for s in info["streams"])
    assert 3.8 < float(info["format"]["duration"]) < 4.3  # 4 s clip


@needs_ffmpeg
def test_clip_render_without_captions_and_failure_marks_the_clip(source_mp4: Path, tmp_path: Path) -> None:
    repo = make_repo()
    repo.sources[SRC].update(status="ready", duration_seconds=6.0, width=1280, height=720, fps=30.0)
    clip_render(make_ctx(repo, LocalStorage(source_mp4), tmp_path, {"clipId": CLIP}))
    assert repo.clips[CLIP]["status"] == "rendered"

    broken = make_repo()
    broken.sources[SRC].update(status="ready", duration_seconds=6.0, width=1280, height=720, fps=30.0)
    with pytest.raises(PermanentJobError):
        clip_render(make_ctx(broken, LocalStorage(tmp_path / "missing.mp4"), tmp_path, {"clipId": CLIP}))
    assert broken.clips[CLIP]["status"] == "failed" and broken.clips[CLIP]["error_message"]


def test_clip_render_validates_before_touching_ffmpeg(tmp_path: Path) -> None:
    repo = make_repo(end_seconds=90.0)
    repo.sources[SRC].update(status="ready", duration_seconds=600.0, width=1280, height=720, fps=30.0)
    deps_ctx = make_ctx(repo, LocalStorage(tmp_path / "x.mp4"), tmp_path, {"clipId": CLIP})
    # Skip the ffmpeg requirement: validation happens first.
    object.__setattr__(deps_ctx.deps.settings, "ffmpeg_path", FFMPEG or "ffmpeg")
    if not (FFMPEG and FFPROBE):
        pytest.skip("ffmpeg not installed")
    with pytest.raises(PermanentJobError) as exc:
        clip_render(deps_ctx)
    assert exc.value.code == "bad_clip_range"

    not_ready = make_repo()
    with pytest.raises(PermanentJobError) as exc2:
        clip_render(make_ctx(not_ready, LocalStorage(tmp_path / "x.mp4"), tmp_path, {"clipId": CLIP}))
    assert exc2.value.code == "source_not_ready"


@needs_ffmpeg
def test_ready_source_moves_the_project_on_from_awaiting_source(source_mp4: Path, tmp_path: Path) -> None:
    repo = make_repo()
    repo.projects[PROJECT] = {"id": PROJECT, "organization_id": ORG, "status": "awaiting_source"}
    media_extract(make_ctx(repo, LocalStorage(source_mp4), tmp_path, {"sourceVideoId": SRC}))
    assert repo.projects[PROJECT]["status"] == "ready_for_review"

    # A project that is already further along is left alone.
    repo2 = make_repo()
    repo2.projects[PROJECT] = {"id": PROJECT, "organization_id": ORG, "status": "completed"}
    media_extract(make_ctx(repo2, LocalStorage(source_mp4), tmp_path, {"sourceVideoId": SRC}))
    assert repo2.projects[PROJECT]["status"] == "completed"


# -- source cache and automatic captions ------------------------------------------------
class DownloadingStorage(LocalStorage):
    """Like LocalStorage, but its signed URL is unusable: jobs must read the downloaded local copy."""

    def __init__(self, source: Path) -> None:
        super().__init__(source)
        self.downloads = 0

    def signed_url(self, bucket: str, path: str, expires_seconds: int = 3600) -> str:
        return "http://127.0.0.1:9/never-used.mp4"

    def download(self, bucket: str, path: str, dest: Path) -> None:
        self.downloads += 1
        dest.write_bytes(self.source.read_bytes())


def with_cache(ctx: JobContext, cache_dir: Path) -> JobContext:
    from app.media.cache import SourceCache

    deps = Deps(
        settings=ctx.deps.settings,
        repo=ctx.deps.repo,
        storage=ctx.deps.storage,
        transcriber=ctx.deps.transcriber,
        source_cache=SourceCache(cache_dir, 1024**3),
    )
    return JobContext(job=ctx.job, work_dir=ctx.work_dir, report=ctx.report, deps=deps)


@needs_ffmpeg
def test_jobs_read_the_local_cached_copy_and_download_only_once(source_mp4: Path, tmp_path: Path) -> None:
    repo = make_repo()
    repo.sources[SRC].update(
        status="ready",
        duration_seconds=6.0,
        width=1280,
        height=720,
        fps=30.0,
        size_bytes=source_mp4.stat().st_size,
    )
    storage = DownloadingStorage(source_mp4)
    cache_dir = tmp_path / "cache"

    for name in ("w1", "w2"):
        (tmp_path / name).mkdir()
    caption_generate(with_cache(make_ctx(repo, storage, tmp_path / "w1", {"clipId": CLIP}), cache_dir))
    clip_render(with_cache(make_ctx(repo, storage, tmp_path / "w2", {"clipId": CLIP}), cache_dir))

    assert repo.clips[CLIP]["status"] == "rendered"
    assert storage.downloads == 1  # the render reused the copy fetched for the captions


@needs_ffmpeg
def test_render_listens_for_speech_when_asked_and_there_are_no_captions(
    source_mp4: Path, tmp_path: Path
) -> None:
    repo = make_repo()
    repo.sources[SRC].update(status="ready", duration_seconds=6.0, width=1280, height=720, fps=30.0)
    ctx = make_ctx(repo, LocalStorage(source_mp4), tmp_path, {"clipId": CLIP, "autoCaptions": True})
    result = clip_render(ctx)
    assert result["captionsGenerated"] == 1 and result["captionSegments"] == 1
    assert repo.captions[CLIP][0]["text"] == "hello brave new world"  # saved for the editor too


@needs_ffmpeg
def test_render_does_not_transcribe_unless_asked_or_when_captions_exist(
    source_mp4: Path, tmp_path: Path
) -> None:
    repo = make_repo()
    repo.sources[SRC].update(status="ready", duration_seconds=6.0, width=1280, height=720, fps=30.0)
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
    result = clip_render(make_ctx(repo, LocalStorage(source_mp4), tmp_path / "a", {"clipId": CLIP}))
    assert result["captionsGenerated"] == 0 and CLIP not in repo.captions

    repo.captions[CLIP] = [
        {"segment_index": 0, "start_seconds": 0.0, "end_seconds": 1.0, "text": "mine", "words": []}
    ]
    ctx = make_ctx(repo, LocalStorage(source_mp4), tmp_path / "b", {"clipId": CLIP, "autoCaptions": True})
    assert clip_render(ctx)["captionsGenerated"] == 0 and repo.captions[CLIP][0]["text"] == "mine"


def test_storage_streams_downloads_to_disk(tmp_path: Path) -> None:
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":  # signing request
            return httpx.Response(200, json={"signedURL": "/object/sign/b/p.mp4?token=t"})
        return httpx.Response(200, content=b"v" * 3_000_000)  # the download itself

    storage = SupabaseStorage(
        "http://x.local", "sb_secret_abc", httpx.Client(transport=httpx.MockTransport(handler))
    )
    dest = tmp_path / "p.mp4"
    storage.download("b", "p.mp4", dest)
    assert dest.stat().st_size == 3_000_000


def test_parse_probe_ignores_cover_art_streams() -> None:
    """A video with an attached cover image (listed as a PNG 'video') must report the real video."""
    info = media.parse_probe(
        {
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "png",
                    "width": 1280,
                    "height": 720,
                    "disposition": {"attached_pic": 1},
                },
                {
                    "codec_type": "video",
                    "codec_name": "vp9",
                    "width": 1920,
                    "height": 1080,
                    "avg_frame_rate": "30/1",
                },
                {"codec_type": "audio", "codec_name": "aac"},
            ],
            "format": {"duration": "1127.9"},
        }
    )
    assert (info.width, info.height, info.video_codec, info.audio_codec) == (1920, 1080, "vp9", "aac")
    only_art = media.parse_probe(
        {
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "png",
                    "width": 8,
                    "height": 8,
                    "disposition": {"attached_pic": 1},
                }
            ]
        }
    )
    assert only_art.video_codec == "png"  # nothing better to report; the job still fails on duration


TAGS = ["-metadata", "title=GTA Őő — funny moments", "-y"]


@needs_ffmpeg
def test_probe_reads_files_whose_tags_are_not_cp1252(tmp_path: Path) -> None:
    """A title with characters outside cp1252 once crashed the output reader and looked like 'no video'."""
    assert FFMPEG and FFPROBE
    path = tmp_path / "tagged.mp4"
    subprocess.run(  # noqa: S603
        [
            FFMPEG,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=10:duration=1",
            *TAGS,
            str(path),
        ],
        check=True,
    )
    info = media.probe(FFPROBE, str(path))
    assert info.has_video and (info.width, info.height) == (320, 240)


def test_balanced_crops_4_5_and_enlarges_less_than_fill() -> None:
    assert media.plan_crop(1920, 1080, 0.5, (4, 5)) == (864, 1080, 528, 0)
    graph = media.build_video_filter(
        mode="balanced", width=1920, height=1080, center_x=0.5, fps=30, ass_name=None, fonts_dir=None
    )
    assert "crop=864:1080:528:0,scale=1080:1350" in graph and "overlay=(W-w)/2:(H-h)/2" in graph
    assert "luma_amount=0.40" in graph  # 1.25x enlargement -> light sharpening


def test_sharpening_follows_the_enlargement() -> None:
    assert media.sharpen_filter(1.0) == "" and media.sharpen_filter(0.56) == ""  # never on downscales
    assert "luma_amount=0.61" in media.sharpen_filter(1080 / 606)  # fill from 1080p
    assert "luma_amount=0.90" in media.sharpen_filter(4.0)  # capped
    fit = media.build_video_filter(
        mode="fit", width=1920, height=1080, center_x=0.5, fps=30, ass_name=None, fonts_dir=None
    )
    assert "unsharp" not in fit  # 1920 -> 1080 wide is a downscale
    with pytest.raises(ValueError):
        media.build_video_filter(
            mode="zoom", width=1, height=1, center_x=0, fps=30, ass_name=None, fonts_dir=None
        )
