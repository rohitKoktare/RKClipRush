"""Music, voiceover and the audio mix: pure planning plus real FFmpeg renders."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from app.captions.ass import Segment
from app.config import Settings
from app.domain.enums import JobStatus, JobType
from app.jobs.context import JobContext
from app.jobs.deps import Deps
from app.jobs.errors import PermanentJobError
from app.jobs.media_jobs import clip_render
from app.media import audio
from app.media.audio import (
    DUCK_LEVEL,
    MAX_SPEEDUP,
    build_audio_mix,
    duck_expression,
    plan_voiceover,
    read_audio_settings,
)
from app.media.voice import VOICE_IDS, PiperSpeaker
from app.queue.redis_queue import JobRecord

from .conftest import REPO_ROOT
from .test_media import CLIP, FFMPEG, FFPROBE, ORG, SRC, LocalStorage, make_repo, needs_ffmpeg

RATE = 22050
TRACK = "track-1"


def seg(start: float, end: float, text: str, voiced: bool = True) -> Segment:
    return Segment(start, end, text, (), voiced=voiced)


def tone_speaker(seconds_per_char: float = 0.05) -> Any:
    """Fake TTS: a tone whose length grows with the text and shrinks with the pace (length_scale)."""
    calls: list[tuple[str, float]] = []

    def speak(text: str, length_scale: float) -> tuple[Any, int]:
        calls.append((text, length_scale))
        n = int(len(text) * seconds_per_char * length_scale * RATE)
        t = np.arange(n, dtype=np.float32) / RATE
        return (0.5 * np.sin(2 * np.pi * 300 * t)).astype(np.float32), RATE

    speak.calls = calls  # type: ignore[attr-defined]
    return speak


# -- settings ----------------------------------------------------------------------
def test_read_audio_settings_defaults_and_partial_values() -> None:
    default = read_audio_settings({})
    assert default.original_volume == 1 and default.music is None and default.voiceover.enabled is False
    assert read_audio_settings(None) == default

    parsed = read_audio_settings(
        {
            "originalVolume": 0.2,
            "music": {"trackId": TRACK, "startAt": 30, "volume": 0.5, "fadeOut": False},
            "voiceover": {
                "enabled": True,
                "voice": "en_GB-cori-medium",
                "speed": 1.2,
                "volume": 1,
                "duck": False,
            },
        }
    )
    assert parsed.original_volume == 0.2
    assert parsed.music is not None and (parsed.music.start_at, parsed.music.fade_out) == (30, False)
    assert parsed.voiceover.voice == "en_GB-cori-medium" and parsed.voiceover.speed == 1.2


def test_read_audio_settings_drops_only_the_invalid_part() -> None:
    parsed = read_audio_settings(
        {"originalVolume": 9, "music": {"trackId": TRACK, "startAt": -1}, "voiceover": {"voice": "evil"}}
    )
    assert (
        parsed.original_volume == 1 and parsed.music is None and parsed.voiceover.voice == "en_US-joe-medium"
    )


def test_voice_ids_match_the_web_contract_and_the_model() -> None:
    ts = (REPO_ROOT / "packages/api-contracts/src/audio.ts").read_text(encoding="utf-8")
    block = re.search(r"export const VOICES = \[(.*?)\] as const;", ts, re.S)
    assert block
    assert re.findall(r'id: "([^"]+)"', block.group(1)) == list(VOICE_IDS)
    assert set(audio.VoiceId.__args__) == set(VOICE_IDS)  # type: ignore[attr-defined]


def test_piper_speaker_rejects_unlisted_voices(tmp_path: Path) -> None:
    with pytest.raises(PermanentJobError):
        PiperSpeaker(tmp_path).speak("hi", "en_US-lessac-medium", 1.0)  # non-commercial licence


# -- voiceover timing --------------------------------------------------------------
def test_plan_voiceover_places_each_line_at_its_caption() -> None:
    plan = plan_voiceover([seg(1.0, 3.0, "hello there"), seg(5.0, 7.0, "go go")], 10.0, 1.0, tone_speaker())
    assert plan is not None and plan.rate == RATE
    assert len(plan.samples) == int(10.0 * RATE) + 1
    assert [line.start for line in plan.lines] == [1.0, 5.0]
    assert plan.lines[0].end == pytest.approx(1.0 + 11 * 0.05, abs=0.01)
    # Silence before the first line, sound during it.
    assert np.abs(plan.samples[: int(0.9 * RATE)]).max() == 0
    assert np.abs(plan.samples[int(1.1 * RATE) : int(1.4 * RATE)]).max() > 0.4


def test_plan_voiceover_speeds_up_then_trims_lines_that_overrun() -> None:
    speak = tone_speaker(seconds_per_char=0.1)
    # "abcdefghij" = 1.0 s of speech; the slot before the next caption is 0.8 s.
    plan = plan_voiceover([seg(0.0, 0.8, "abcdefghij"), seg(0.85, 2, "x")], 3.0, 1.0, speak)
    assert plan is not None
    first = plan.lines[0]
    assert first.sped_up and not first.trimmed and first.end <= 0.85
    assert speak.calls[1] == ("abcdefghij", pytest.approx(1 / (1.0 / 0.8)))

    # Far too long: the 35% speed-up is not enough, so the line is cut with a fade.
    plan = plan_voiceover([seg(0.0, 0.4, "abcdefghij"), seg(0.5, 2, "x")], 3.0, 1.0, tone_speaker(0.1))
    assert plan is not None and plan.lines[0].trimmed and plan.lines[0].end <= 0.5
    assert 1.0 / MAX_SPEEDUP > 0.45  # sanity: the speed-up alone could not fit 1 s into 0.45 s


def test_plan_voiceover_speed_setting_and_empty_input() -> None:
    speak = tone_speaker()
    plan_voiceover([seg(0, 2, "hi")], 5.0, 1.25, speak)
    assert speak.calls[0][1] == pytest.approx(0.8)
    assert plan_voiceover([], 5.0, 1.0, speak) is None
    assert plan_voiceover([seg(0, 1, "   ")], 5.0, 1.0, speak) is None
    assert plan_voiceover([seg(6, 7, "late")], 5.0, 1.0, speak) is None  # after the end of the short


def test_plan_voiceover_speaks_only_lines_marked_voiced() -> None:
    speak = tone_speaker()
    segments = [
        seg(0.0, 3.0, "there seems to be some activity", voiced=False),  # the game's own speech
        seg(1.0, 2.0, "best moments of gta 6"),
        seg(2.5, 4.0, "another transcribed line", voiced=False),
    ]
    plan = plan_voiceover(segments, 10.0, 1.0, speak)
    assert plan is not None and [line.start for line in plan.lines] == [1.0]
    assert [text for text, _ in speak.calls] == ["best moments of gta 6"]
    # The slot runs to the end of the short, not to the next (silent) caption: no speed-up.
    assert not plan.lines[0].sped_up
    assert plan_voiceover([seg(0, 2, "game speech", voiced=False)], 5.0, 1.0, speak) is None


def test_last_line_is_cut_at_the_end_of_the_short() -> None:
    plan = plan_voiceover([seg(4.5, 5, "a long final sentence here")], 5.0, 1.0, tone_speaker(0.1))
    assert plan is not None and plan.lines[0].end <= 5.0 and len(plan.samples) == int(5.0 * RATE) + 1


# -- mix graph ---------------------------------------------------------------------
def test_duck_expression_ramps_down_and_up() -> None:
    assert duck_expression([]) == "1"
    expr = duck_expression([(1.0, 2.0), (3.0, 4.5)])
    assert expr.startswith(f"1-{1 - DUCK_LEVEL:g}*max(") and expr.count("clip(") == 2
    assert "(t-0.85)/0.15" in expr and "(4.65-t)/0.15" in expr


def test_mix_source_only_keeps_the_game_audio() -> None:
    plan = build_audio_mix(
        duration=10, source_has_audio=True, original_volume=1, music=None, voice_volume=None
    )
    assert plan.filter is not None and plan.music_input is None and plan.voice_input is None
    assert plan.filter.startswith("[0:a:0]") and "amix" not in plan.filter and plan.filter.endswith("[aout]")


def test_mix_is_silent_without_any_audio() -> None:
    muted = build_audio_mix(
        duration=10, source_has_audio=True, original_volume=0, music=None, voice_volume=None
    )
    assert muted.filter is None
    no_track = build_audio_mix(
        duration=10, source_has_audio=False, original_volume=1, music=None, voice_volume=None
    )
    assert no_track.filter is None


def test_mix_music_and_voice_with_ducking() -> None:
    music = read_audio_settings(
        {"music": {"trackId": TRACK, "startAt": 12, "volume": 0.4, "fadeOut": True}}
    ).music
    plan = build_audio_mix(
        duration=20,
        source_has_audio=True,
        original_volume=0.5,
        music=music,
        voice_volume=1.0,
        duck_intervals=[(1.0, 2.0)],
    )
    assert (plan.music_input, plan.voice_input) == (1, 2)
    graph = plan.filter or ""
    assert "[1:a:0]" in graph and "[2:a:0]" in graph and "afade=t=out:st=18.5:d=1.5" in graph
    assert "amix=inputs=3:duration=longest:normalize=0" in graph
    # Game audio and music duck; the voice itself does not.
    assert graph.count("eval=frame") == 2
    voice_chain = next(c for c in graph.split(";") if c.startswith("[2:a:0]"))
    assert "eval=frame" not in voice_chain


def test_mix_normalises_loudness_before_the_limiter() -> None:
    plan = build_audio_mix(
        duration=10, source_has_audio=True, original_volume=1, music=None, voice_volume=None, normalize=True
    )
    assert plan.filter is not None
    assert "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,alimiter" in plan.filter
    assert read_audio_settings({}).normalize is True
    assert read_audio_settings({"normalize": False}).normalize is False


def test_mix_without_source_audio_numbers_inputs_from_one() -> None:
    plan = build_audio_mix(
        duration=5, source_has_audio=False, original_volume=1, music=None, voice_volume=1.0
    )
    assert plan.voice_input == 1 and plan.filter is not None and "[0:a" not in plan.filter


# -- real renders ------------------------------------------------------------------
@pytest.fixture(scope="module")
def music_wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not FFMPEG:
        pytest.skip("ffmpeg not installed")
    path = tmp_path_factory.mktemp("music") / "song.wav"
    subprocess.run(  # noqa: S603
        [FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=880:duration=20", "-y", str(path)],
        check=True,
    )
    return path


VOLUMEDETECT = ("-af", "volumedetect", "-f", "null", "-")


def mean_volume(path: Path, start: float, length: float) -> float:
    """Mean loudness in dB of a slice of the file's audio (-91 is digital silence)."""
    assert FFMPEG
    out = subprocess.run(  # noqa: S603
        [FFMPEG, "-v", "info", "-ss", str(start), "-t", str(length), "-i", str(path), *VOLUMEDETECT],
        capture_output=True,
        text=True,
        check=True,
    ).stderr
    match = re.search(r"mean_volume: (-?[\d.]+) dB", out)
    return float(match.group(1)) if match else -91.0


def audio_ctx(repo: Any, storage: LocalStorage, work: Path, speaker: Any | None = None) -> JobContext:
    deps = Deps(
        settings=Settings(ffmpeg_path=FFMPEG, ffprobe_path=FFPROBE),
        repo=repo,
        storage=storage,
        speaker=speaker,
    )
    job = JobRecord(
        "job", JobType.CLIP_RENDER, {"clipId": CLIP}, "k", 1, 3, JobStatus.RUNNING, 0, None, None, None
    )
    return JobContext(job=job, work_dir=work, report=lambda _p, _s: None, deps=deps)


class ToneSpeaker:
    def __init__(self) -> None:
        self.voices: list[str] = []

    def speak(self, text: str, voice: str, length_scale: float) -> tuple[Any, int]:
        self.voices.append(voice)
        return tone_speaker()(text, length_scale)


def ready_repo(audio_settings: dict[str, Any], captions: list[dict[str, Any]] | None = None) -> Any:
    repo = make_repo(audio=audio_settings)
    repo.sources[SRC].update(status="ready", duration_seconds=6.0, width=1280, height=720, fps=30.0)
    repo.audio_tracks[TRACK] = {
        "id": TRACK,
        "organization_id": ORG,
        "storage_bucket": "audio-tracks",
        "storage_path": "org-1/audio/song.wav",
        "size_bytes": None,
        "duration_seconds": 20.0,
    }
    if captions is not None:
        repo.captions[CLIP] = captions
    return repo


def rendered(storage: LocalStorage, tmp_path: Path) -> Path:
    out = tmp_path / "result.mp4"
    out.write_bytes(next(v for k, v in storage.uploads.items() if k.endswith(".mp4")))
    return out


@needs_ffmpeg
def test_render_with_music_replacing_the_game_audio(
    source_mp4: Path, music_wav: Path, tmp_path: Path
) -> None:
    repo = ready_repo(
        {"originalVolume": 0, "music": {"trackId": TRACK, "startAt": 5, "volume": 0.8, "fadeOut": True}}
    )
    storage = LocalStorage(source_mp4, {"org-1/audio/song.wav": music_wav})
    result = clip_render(audio_ctx(repo, storage, tmp_path))
    assert result["music"] is True and result["voiceoverLines"] == 0
    out = rendered(storage, tmp_path)
    assert mean_volume(out, 0.5, 1.0) > -30  # music is audible
    assert mean_volume(out, 3.9, 0.1) < mean_volume(out, 0.5, 1.0) - 10  # faded out at the end


@needs_ffmpeg
def test_render_voiceover_ducks_the_game_audio(source_mp4: Path, tmp_path: Path) -> None:
    speaker = ToneSpeaker()
    captions = [
        {
            "segment_index": 0,
            "start_seconds": 2.0,
            "end_seconds": 3.5,
            "text": "watch this jump",
            "words": [],
            "voiceover": True,
        }
    ]
    repo = ready_repo(
        {"originalVolume": 1, "voiceover": {"enabled": True, "voice": "en_US-kristin-medium", "duck": True}},
        captions,
    )
    storage = LocalStorage(source_mp4)
    result = clip_render(audio_ctx(repo, storage, tmp_path, speaker))
    assert result["voiceoverLines"] == 1 and speaker.voices == ["en_US-kristin-medium"]
    out = rendered(storage, tmp_path)
    assert -40 < mean_volume(out, 0.3, 1.0) < 0  # game audio alone before the voice


@needs_ffmpeg
def test_render_voiceover_alone_is_silent_between_lines(source_mp4: Path, tmp_path: Path) -> None:
    captions = [
        {
            "segment_index": 0,
            "start_seconds": 2.0,
            "end_seconds": 3.5,
            "text": "watch this jump",
            "words": [],
            "voiceover": True,
        }
    ]
    repo = ready_repo({"originalVolume": 0, "voiceover": {"enabled": True}}, captions)
    storage = LocalStorage(source_mp4)
    clip_render(audio_ctx(repo, storage, tmp_path, ToneSpeaker()))
    out = rendered(storage, tmp_path)
    assert mean_volume(out, 0.2, 1.0) < -60  # nothing before the voice
    assert mean_volume(out, 2.1, 0.5) > -30  # the voice


@needs_ffmpeg
def test_render_fully_muted_short_has_no_audio_stream(source_mp4: Path, tmp_path: Path) -> None:
    repo = ready_repo({"originalVolume": 0})
    storage = LocalStorage(source_mp4)
    clip_render(audio_ctx(repo, storage, tmp_path))
    assert FFPROBE
    streams = subprocess.run(  # noqa: S603
        [
            FFPROBE,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "csv=p=0",
            str(rendered(storage, tmp_path)),
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert streams == ["video"]


@needs_ffmpeg
def test_render_without_a_deleted_or_foreign_track(source_mp4: Path, tmp_path: Path) -> None:
    repo = ready_repo({"music": {"trackId": TRACK, "startAt": 0, "volume": 1, "fadeOut": False}})
    repo.audio_tracks[TRACK]["organization_id"] = "someone-else"  # never readable across workspaces
    result = clip_render(audio_ctx(repo, LocalStorage(source_mp4), tmp_path))
    assert result["music"] is False and result["musicMissing"] is True
    assert repo.clips[CLIP]["status"] == "rendered"


def test_render_rejects_music_starting_past_the_end_of_the_song(tmp_path: Path) -> None:
    repo = ready_repo({"music": {"trackId": TRACK, "startAt": 25, "volume": 1, "fadeOut": False}})
    with pytest.raises(PermanentJobError, match="after the end of the song"):
        clip_render(audio_ctx(repo, LocalStorage(tmp_path / "unused.mp4"), tmp_path))
    assert repo.clips[CLIP]["status"] == "failed"


def test_real_piper_voice_speaks(tmp_path: Path) -> None:
    """Runs only with CLIPRUSH_TEST_VOICES_DIR pointing at a folder with en_US-joe-medium (or network)."""
    import os

    voices = os.environ.get("CLIPRUSH_TEST_VOICES_DIR")
    if not voices:
        pytest.skip("set CLIPRUSH_TEST_VOICES_DIR to run the real Piper voice")
    pytest.importorskip("piper")
    speaker = PiperSpeaker(Path(voices))
    normal, rate = speaker.speak("Watch this escape.", "en_US-joe-medium", 1.0)
    fast, _ = speaker.speak("Watch this escape.", "en_US-joe-medium", 0.7)
    assert rate == 22050 and 0.5 < len(normal) / rate < 3.0
    assert len(fast) < len(normal) * 0.85  # smaller length_scale = faster speech
    assert np.abs(normal).max() > 0.1


@needs_ffmpeg
def test_normalisation_lifts_quiet_game_audio(tmp_path: Path) -> None:
    assert FFMPEG
    quiet = tmp_path / "quiet.mp4"
    lavfi = ["-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=6", "-f", "lavfi"]
    tone = ["-i", "sine=frequency=440:duration=6", "-af", "volume=0.03"]
    encode = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
    subprocess.run([FFMPEG, "-v", "error", *lavfi, *tone, *encode, "-y", str(quiet)], check=True)  # noqa: S603
    levels = {}
    for normalize in (False, True):
        repo = ready_repo({"normalize": normalize})
        storage = LocalStorage(quiet)
        work = tmp_path / str(normalize)
        work.mkdir()
        clip_render(audio_ctx(repo, storage, work))
        levels[normalize] = mean_volume(rendered(storage, work), 0.5, 3.0)
    assert levels[True] > levels[False] + 10, levels  # a 3% tone is brought up towards -14 LUFS
