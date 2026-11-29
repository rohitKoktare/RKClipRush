"""Text-to-speech for voiceovers.

Uses Piper (open source, runs on CPU, no API key). Voice models (~60 MB each) are
downloaded from the official rhasspy/piper-voices repository on first use and kept
in `voices_dir`. Only voices whose training data allows commercial use are allowed
(see VOICE_IDS); swap in another engine by implementing `Speaker`.
"""

from __future__ import annotations

import logging
import threading
import wave
from pathlib import Path
from typing import Any, Protocol

from app.jobs.errors import PermanentJobError, RetryableJobError

log = logging.getLogger(__name__)

# Keep in sync with VOICES in packages/api-contracts/src/audio.ts (checked by a test).
VOICE_IDS: tuple[str, ...] = (
    "en_US-joe-medium",  # CC0
    "en_US-john-medium",  # public domain (LibriVox)
    "en_US-kristin-medium",  # public domain (LibriVox)
    "en_GB-cori-medium",  # CC BY 4.0 (NVIDIA Hi-Fi TTS)
)


class Speaker(Protocol):
    def speak(self, text: str, voice: str, length_scale: float) -> tuple[Any, int]:
        """Returns (mono float32 samples in [-1, 1], sample rate)."""
        ...


class PiperSpeaker:
    def __init__(self, voices_dir: Path) -> None:
        self._dir = voices_dir
        self._voices: dict[str, Any] = {}
        self._lock = threading.Lock()

    def _voice(self, voice: str) -> Any:
        if voice not in VOICE_IDS:
            raise PermanentJobError(f"Unknown voice {voice!r}.", code="bad_voice")
        with self._lock:
            if voice in self._voices:
                return self._voices[voice]
            try:
                from piper import PiperVoice
                from piper.download_voices import download_voice
            except ImportError as exc:
                raise PermanentJobError(
                    "Voiceover needs Piper: pip install -e '.[voice]'", code="not_configured"
                ) from exc
            self._dir.mkdir(parents=True, exist_ok=True)
            model = self._dir / f"{voice}.onnx"
            if not model.exists() or not (self._dir / f"{voice}.onnx.json").exists():
                log.info("downloading voice %s", voice)
                try:
                    download_voice(voice, self._dir)
                except OSError as exc:  # network errors from urllib
                    for part in (model, self._dir / f"{voice}.onnx.json"):
                        part.unlink(missing_ok=True)
                    raise RetryableJobError(
                        f"Could not download the voice: {exc}", code="voice_download_failed"
                    ) from exc
            loaded = PiperVoice.load(model)
            self._voices[voice] = loaded
            return loaded

    def speak(self, text: str, voice: str, length_scale: float) -> tuple[Any, int]:
        import numpy as np
        from piper import SynthesisConfig

        piper_voice = self._voice(voice)
        config = SynthesisConfig(length_scale=length_scale)
        chunks = [chunk.audio_float_array for chunk in piper_voice.synthesize(text, syn_config=config)]
        rate = int(piper_voice.config.sample_rate)
        if not chunks:
            return np.zeros(0, dtype=np.float32), rate
        return np.concatenate(chunks).astype(np.float32), rate


def write_wav(path: Path, samples: Any, rate: int) -> None:
    """Mono 16-bit PCM WAV from float samples in [-1, 1]."""
    import numpy as np

    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())
