"""Audio for shorts: settings, voiceover timing and the FFmpeg mix.

The mix has up to three inputs, each optional:
  source audio  the game/stream sound of the clip, at `originalVolume`
  music         a slice of an uploaded song starting at `startAt`, faded out at the end
  voiceover     each caption spoken by a Piper voice, starting when the caption appears

While the voice speaks, the other two can be "ducked" (lowered) with short ramps so
the voice stays clear. Everything here is pure (no I/O) and unit-tested.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.captions.ass import Segment

DUCK_LEVEL = 0.25  # other audio drops to 25% while the voice speaks
DUCK_RAMP = 0.15  # seconds to fade down / back up
FADE_OUT_SECONDS = 1.5
TARGET_LUFS = -14  # YouTube normalises playback to about -14 LUFS
MAX_SPEEDUP = 1.35  # a line may be read up to 35% faster to fit before the next caption
LINE_GAP = 0.05  # silence kept between consecutive voice lines

# Same ids as app.media.voice.VOICE_IDS (checked by a test).
VoiceId = Literal["en_US-joe-medium", "en_US-john-medium", "en_US-kristin-medium", "en_GB-cori-medium"]


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore", frozen=True)


class MusicSettings(_Model):
    track_id: str = Field(alias="trackId", min_length=1)
    start_at: float = Field(alias="startAt", ge=0, le=3600)
    volume: float = Field(default=0.3, ge=0, le=2)
    fade_out: bool = Field(default=True, alias="fadeOut")


class VoiceoverSettings(_Model):
    enabled: bool = False
    voice: VoiceId = "en_US-joe-medium"
    speed: float = Field(default=1.0, ge=0.7, le=1.5)
    volume: float = Field(default=1.0, ge=0, le=2)
    duck: bool = True


class AudioSettings(_Model):
    original_volume: float = Field(default=1.0, alias="originalVolume", ge=0, le=2)
    # Even out loudness to the level YouTube plays at (-14 LUFS), so quiet footage is not quiet.
    normalize: bool = True
    music: MusicSettings | None = None
    voiceover: VoiceoverSettings = VoiceoverSettings()


def read_audio_settings(raw: Any) -> AudioSettings:
    """Parses clips.audio. Anything invalid falls back to the default for that part, like the web app."""
    data = raw if isinstance(raw, dict) else {}
    try:
        original = AudioSettings.model_validate({"originalVolume": data.get("originalVolume", 1.0)})
        volume = original.original_volume
    except ValidationError:
        volume = 1.0
    try:
        music = MusicSettings.model_validate(data["music"]) if isinstance(data.get("music"), dict) else None
    except ValidationError:
        music = None
    try:
        voiceover = VoiceoverSettings.model_validate(data.get("voiceover") or {})
    except ValidationError:
        voiceover = VoiceoverSettings()
    normalize = data.get("normalize")
    return AudioSettings(
        originalVolume=volume,
        normalize=normalize if isinstance(normalize, bool) else True,
        music=music,
        voiceover=voiceover,
    )


# -- voiceover timing --------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class VoiceLine:
    start: float
    end: float
    sped_up: bool
    trimmed: bool


@dataclass(frozen=True, slots=True)
class VoicePlan:
    samples: Any  # mono float32 numpy array covering the whole short
    rate: int
    lines: tuple[VoiceLine, ...]

    @property
    def intervals(self) -> list[tuple[float, float]]:
        return [(line.start, line.end) for line in self.lines]


SpeakFn = Callable[[str, float], tuple[Any, int]]


def plan_voiceover(
    segments: Sequence[Segment], duration: float, speed: float, speak: SpeakFn
) -> VoicePlan | None:
    """Speaks each caption marked `voiced` at its start time, fitted before the next spoken line begins.

    `speak(text, length_scale)` returns (samples, rate); length_scale 1 is the voice's
    natural pace and smaller is faster. A line too long for its slot is re-spoken up to
    MAX_SPEEDUP faster; if it still does not fit it is cut with a short fade.
    """
    import numpy as np

    spoken = sorted(
        (s for s in segments if s.voiced and s.text.strip() and s.start < duration), key=lambda s: s.start
    )
    if not spoken:
        return None
    base_scale = 1.0 / speed
    lines: list[VoiceLine] = []
    placed: list[tuple[int, Any]] = []
    rate = 0
    for i, seg in enumerate(spoken):
        start = max(0.0, seg.start)
        next_start = spoken[i + 1].start if i + 1 < len(spoken) else duration
        slot = max(0.1, min(next_start, duration) - start - LINE_GAP)
        samples, rate = speak(seg.text.strip(), base_scale)
        length = len(samples) / rate if rate else 0.0
        sped_up = trimmed = False
        if length > slot + 1e-3:
            factor = min(MAX_SPEEDUP, length / slot)
            samples, rate = speak(seg.text.strip(), base_scale / factor)
            length = len(samples) / rate
            sped_up = True
        if length > slot + 1e-3:
            keep = int(slot * rate)
            fade = min(keep, int(0.08 * rate))
            samples = samples[:keep].copy()
            if fade:
                samples[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
            length = keep / rate
            trimmed = True
        placed.append((round(start * rate), samples))
        lines.append(VoiceLine(round(start, 3), round(start + length, 3), sped_up, trimmed))

    total = np.zeros(int(duration * rate) + 1, dtype=np.float32)
    for offset, samples in placed:
        end = min(len(total), offset + len(samples))
        total[offset:end] += samples[: end - offset]
    return VoicePlan(samples=total, rate=rate, lines=tuple(lines))


# -- mix ---------------------------------------------------------------------------
def _num(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".") or "0"


def duck_expression(
    intervals: Sequence[tuple[float, float]], level: float = DUCK_LEVEL, ramp: float = DUCK_RAMP
) -> str:
    """FFmpeg `volume` expression: 1 normally, `level` while the voice speaks, with linear ramps."""
    if not intervals:
        return "1"
    # Each interval contributes a trapezoid in [0, 1]; take the largest and map it to the volume.
    terms = [
        f"clip(min((t-{_num(a - ramp)})/{_num(ramp)},({_num(b + ramp)}-t)/{_num(ramp)}),0,1)"
        for a, b in intervals
    ]
    peak = terms[0]
    for term in terms[1:]:
        peak = f"max({peak},{term})"
    return f"1-{_num(1 - level)}*{peak}"


@dataclass(frozen=True, slots=True)
class MixPlan:
    """What the audio part of the render looks like.

    `filter` is a filtergraph fragment ending in [aout], or None when the short is silent.
    `music_input` / `voice_input` are the ffmpeg input indexes the caller must add (in order).
    """

    filter: str | None
    music_input: int | None
    voice_input: int | None


def build_audio_mix(
    *,
    duration: float,
    source_has_audio: bool,
    original_volume: float,
    music: MusicSettings | None,
    voice_volume: float | None,
    duck_intervals: Sequence[tuple[float, float]] = (),
    normalize: bool = False,
) -> MixPlan:
    """Filtergraph for source audio (input 0), music and voiceover (the next inputs)."""
    fmt = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
    duck = f",volume='{duck_expression(duck_intervals)}':eval=frame" if duck_intervals else ""
    chains: list[str] = []
    labels: list[str] = []
    next_input = 1

    if source_has_audio and original_volume > 0:
        chains.append(f"[0:a:0]{fmt},volume={_num(original_volume)}{duck}[src]")
        labels.append("[src]")

    music_input = None
    if music is not None and music.volume > 0:
        music_input = next_input
        next_input += 1
        fade = ""
        if music.fade_out and duration > FADE_OUT_SECONDS * 2:
            fade = f",afade=t=out:st={_num(duration - FADE_OUT_SECONDS)}:d={_num(FADE_OUT_SECONDS)}"
        chains.append(f"[{music_input}:a:0]{fmt},volume={_num(music.volume)}{fade}{duck}[music]")
        labels.append("[music]")

    voice_input = None
    if voice_volume is not None and voice_volume > 0:
        voice_input = next_input
        chains.append(f"[{voice_input}:a:0]{fmt},volume={_num(voice_volume)}[voice]")
        labels.append("[voice]")

    if not labels:
        return MixPlan(filter=None, music_input=None, voice_input=None)
    # Optional loudness normalisation to YouTube's playback level, then a limiter (auto-gain off)
    # that catches peaks when loud game audio, music and voice overlap.
    limiter = "alimiter=limit=0.95:level=0"
    if normalize:
        limiter = f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11,aresample=48000,{limiter}"
    if len(labels) == 1:
        mix = f"{labels[0]}{limiter}[aout]"
    else:
        mix = f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,{limiter}[aout]"
    return MixPlan(filter=";".join([*chains, mix]), music_input=music_input, voice_input=voice_input)
