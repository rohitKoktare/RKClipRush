"""Caption styling and ASS subtitle generation.

Captions are burned into the video by ffmpeg's `subtitles` filter (libass).
Everything here is pure so the look can be tested without rendering.

The style model mirrors `captionStyleSchema` in packages/api-contracts and the
presets in apps/web/src/lib/captions/presets.ts (camelCase on the wire). Sizes
are in pixels at 1080x1920, the output resolution, so what the editor preview
shows is what gets rendered.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

PLAY_W, PLAY_H = 1080, 1920
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

# Vertical anchors as a share of the frame height, matching the web preview.
TOP_MARGIN = 0.14
BOTTOM_MARGIN = 0.16
ALIGNMENT = {"top": 8, "middle": 5, "bottom": 2}  # ASS numpad alignment


class CaptionStyle(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="ignore")

    font_family: str = Field(default="Inter", min_length=1, max_length=60)
    font_size: int = Field(default=72, ge=16, le=200)
    font_weight: int = Field(default=800, ge=100, le=900)
    text_color: str = "#FFFFFF"
    highlight_color: str = "#FACC15"
    outline_color: str = "#000000"
    outline_width: int = Field(default=6, ge=0, le=24)
    position: Literal["top", "middle", "bottom"] = "bottom"
    uppercase: bool = False
    animation: Literal["none", "pop", "karaoke"] = "none"
    max_words_per_line: int = Field(default=4, ge=1, le=10)

    @field_validator("text_color", "highlight_color", "outline_color")
    @classmethod
    def _hex(cls, value: str) -> str:
        if not HEX.match(value):
            raise ValueError("colours must look like #RRGGBB")
        return value.upper()


def merge_style(base: Mapping[str, Any] | None, overrides: Mapping[str, Any] | None) -> CaptionStyle:
    """Template style first, then the clip's own overrides on top."""
    return CaptionStyle.model_validate({**(base or {}), **(overrides or {})})


@dataclass(frozen=True, slots=True)
class Word:
    word: str
    start: float
    end: float


@dataclass(frozen=True, slots=True)
class Segment:
    """Caption segment. Times are seconds relative to the start of the clip."""

    start: float
    end: float
    text: str
    words: Sequence[Word] = field(default_factory=tuple)
    #: Whether the voiceover speaks this line (captions are shown either way).
    voiced: bool = False


# -- helpers -----------------------------------------------------------------------
def ass_color(hex_color: str, alpha: int = 0) -> str:
    """#RRGGBB -> ASS &HAABBGGRR (alpha 0 = opaque)."""
    r, g, b = hex_color[1:3], hex_color[3:5], hex_color[5:7]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def ass_time(seconds: float) -> str:
    cs = max(0, round(seconds * 100))
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def escape_text(text: str) -> str:
    """Strips ASS control characters from untrusted text (override blocks, line breaks)."""
    cleaned = text.replace("\\", " ").replace("{", "(").replace("}", ")")
    return " ".join(cleaned.split())


def even_words(text: str, start: float, end: float) -> list[Word]:
    """Spreads words evenly over a segment: used when a segment has no word timing
    (for example after the user edited its text)."""
    tokens = text.split()
    if not tokens or end <= start:
        return []
    step = (end - start) / len(tokens)
    return [Word(t, start + i * step, start + (i + 1) * step) for i, t in enumerate(tokens)]


def _words_for(segment: Segment) -> list[Word]:
    words = [w for w in segment.words if w.word.strip() and w.end > w.start]
    return words or even_words(segment.text, segment.start, segment.end)


def chunk_words(words: Sequence[Word], per_line: int) -> list[list[Word]]:
    return [list(words[i : i + per_line]) for i in range(0, len(words), per_line)]


def _display(word: str, style: CaptionStyle) -> str:
    text = escape_text(word.strip())
    return text.upper() if style.uppercase else text


# -- events ------------------------------------------------------------------------
def _plain_event(chunk: Sequence[Word], style: CaptionStyle, end: float) -> tuple[float, float, str]:
    return chunk[0].start, end, " ".join(_display(w.word, style) for w in chunk)


def _karaoke_event(chunk: Sequence[Word], style: CaptionStyle, end: float) -> tuple[float, float, str]:
    """{\\k} sweeps SecondaryColour -> PrimaryColour word by word. Each word's duration runs
    to the next word's start so the sweep has no gaps."""
    parts: list[str] = []
    for i, w in enumerate(chunk):
        stop = chunk[i + 1].start if i + 1 < len(chunk) else max(w.end, end)
        centis = max(1, round((stop - w.start) * 100))
        parts.append(f"{{\\k{centis}}}{_display(w.word, style)}")
    return chunk[0].start, end, " ".join(parts)


def _pop_events(chunk: Sequence[Word], style: CaptionStyle, end: float) -> list[tuple[float, float, str]]:
    """Words appear one at a time with a small scale-pop; the current word uses the highlight
    colour. Only spoken words are shown, so the visible line stays centred as it grows."""
    highlight = ass_color(style.highlight_color)
    shown = [_display(w.word, style) for w in chunk]
    events: list[tuple[float, float, str]] = []
    for i, w in enumerate(chunk):
        stop = chunk[i + 1].start if i + 1 < len(chunk) else end
        pop = r"\fscx118\fscy118\t(0,110,\fscx100\fscy100)"
        current = f"{{\\c{highlight}{pop}}}{shown[i]}{{\\r}}"
        text = " ".join(p for p in (" ".join(shown[:i]), current) if p)
        events.append((w.start, stop, text))
    return events


def build_ass(segments: Sequence[Segment], style: CaptionStyle) -> str:
    """Complete ASS document for the given caption segments."""
    primary = style.highlight_color if style.animation == "karaoke" else style.text_color
    secondary = style.text_color
    margin_v = (
        round(PLAY_H * TOP_MARGIN)
        if style.position == "top"
        else round(PLAY_H * BOTTOM_MARGIN)
        if style.position == "bottom"
        else 0
    )
    bold = -1 if style.font_weight >= 700 else 0
    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {PLAY_W}",
        f"PlayResY: {PLAY_H}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
        "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,"
        "MarginV,Encoding",
        f"Style: Default,{escape_text(style.font_family).replace(',', ' ')},{style.font_size},"
        f"{ass_color(primary)},{ass_color(secondary)},{ass_color(style.outline_color)},&H64000000,{bold},0,0,0,"
        f"100,100,0,0,1,{style.outline_width},0,{ALIGNMENT[style.position]},60,60,{margin_v},1",
        "",
        "[Events]",
        "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]

    lines: list[str] = []
    for segment in sorted(segments, key=lambda s: s.start):
        words = _words_for(segment)
        for chunk in chunk_words(words, style.max_words_per_line):
            # A line stays up until its last word ends, with a minimum on-screen time.
            end = max(chunk[-1].end, chunk[0].start + 0.3)
            if style.animation == "pop":
                events = _pop_events(chunk, style, end)
            elif style.animation == "karaoke":
                events = [_karaoke_event(chunk, style, end)]
            else:
                events = [_plain_event(chunk, style, end)]
            for start, stop, text in events:
                begin, finish = ass_time(start), ass_time(max(stop, start + 0.05))
                lines.append(f"Dialogue: 0,{begin},{finish},Default,,0,0,0,,{text}")
    return "\n".join([*header, *lines, ""])
