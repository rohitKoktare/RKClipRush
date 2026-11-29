"""Speech-to-text with word-level timestamps.

Uses faster-whisper (open source, runs on CPU, no API key). The model is
downloaded on first use and cached by the library. Swap in another provider by
implementing `Transcriber`.
"""

from __future__ import annotations

import threading
import wave
from pathlib import Path
from typing import Any, Protocol

from app.captions.ass import Segment, Word
from app.jobs.errors import PermanentJobError


class Transcriber(Protocol):
    def transcribe(self, wav: Path, language: str | None = None) -> list[Segment]: ...


def load_wav_16k_mono(path: Path) -> Any:
    """Reads the 16 kHz mono PCM WAV that ffmpeg wrote into a float32 array in [-1, 1].

    Passing samples directly avoids faster-whisper's own decoder (PyAV), whose newest
    releases changed an argument faster-whisper still passes.
    """
    import numpy as np

    with wave.open(str(path), "rb") as handle:
        if handle.getframerate() != 16000 or handle.getnchannels() != 1 or handle.getsampwidth() != 2:
            raise PermanentJobError("Audio must be 16 kHz mono 16-bit PCM.", code="bad_audio")
        frames = handle.readframes(handle.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


class FasterWhisperTranscriber:
    def __init__(self, model_size: str = "base", device: str = "cpu", compute_type: str = "int8") -> None:
        self._args = (model_size, device, compute_type)
        self._model: Any = None
        self._lock = threading.Lock()

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel
                except ImportError as exc:
                    raise PermanentJobError(
                        "Transcription needs faster-whisper: pip install -e '.[transcribe]'",
                        code="not_configured",
                    ) from exc
                size, device, compute = self._args
                self._model = WhisperModel(size, device=device, compute_type=compute)
            return self._model

    def transcribe(self, wav: Path, language: str | None = None) -> list[Segment]:
        model = self._load()
        raw_segments, _info = model.transcribe(
            load_wav_16k_mono(wav), word_timestamps=True, vad_filter=True, language=language, beam_size=1
        )
        segments: list[Segment] = []
        for seg in raw_segments:  # a generator: the work happens while iterating
            words = tuple(
                Word(w.word.strip(), float(w.start), float(w.end))
                for w in (seg.words or [])
                if w.word.strip() and w.end > w.start
            )
            text = seg.text.strip()
            if text:
                segments.append(Segment(float(seg.start), float(seg.end), text[:500], words))
        return segments
