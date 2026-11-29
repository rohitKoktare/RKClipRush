"""Timestamp and chapter extraction from public comment and description text.

Pure functions. Input is untrusted user text, so everything is regex-bounded
and results are validated against the video's duration.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import pairwise

# h:mm:ss or m:ss (seconds always two digits). Not part of a longer number, a
# decimal, or a clock time such as "10:30 pm".
_TS = re.compile(
    r"(?<![\d:.])(?:(\d{1,2}):)?([0-5]?\d):([0-5]\d)(?![\d:])(?!\s*(?:[ap]\.?m\b))",
    re.IGNORECASE,
)

MAX_TEXT_CHARS = 2000  # ignore the rest of very long comments


def extract_timestamps(text: str, duration_seconds: float | None = None) -> list[int]:
    """Returns the distinct timestamps (seconds) mentioned in `text`, in order.

    Values beyond `duration_seconds` are dropped: they are not about this video.
    """
    found: list[int] = []
    for match in _TS.finditer(text[:MAX_TEXT_CHARS]):
        hours = int(match.group(1)) if match.group(1) else 0
        seconds = hours * 3600 + int(match.group(2)) * 60 + int(match.group(3))
        if duration_seconds is not None and seconds > duration_seconds:
            continue
        if seconds not in found:
            found.append(seconds)
    return found


@dataclass(frozen=True, slots=True)
class Chapter:
    start_seconds: int
    title: str


# The dashes are deliberate: creators use hyphens, en dashes and em dashes as separators.
_CHAPTER_LINE = re.compile(
    r"^\s*[-–•*]?\s*\(?(?:(\d{1,2}):)?([0-5]?\d):([0-5]\d)\)?\s*[-–—:.)]*\s*(\S.*?)\s*$"  # noqa: RUF001
)


def parse_chapters(description: str, duration_seconds: float | None = None) -> list[Chapter]:
    """Chapters as YouTube defines them: the list starts at 0:00, has at least
    three entries, and each chapter lasts at least 10 seconds.

    Returns [] when the description does not form a valid chapter list.
    """
    chapters: list[Chapter] = []
    for line in description[:20000].splitlines():
        match = _CHAPTER_LINE.match(line)
        if not match:
            continue
        hours = int(match.group(1)) if match.group(1) else 0
        start = hours * 3600 + int(match.group(2)) * 60 + int(match.group(3))
        title = match.group(4)[:100]
        if duration_seconds is not None and start >= duration_seconds:
            continue
        chapters.append(Chapter(start, title))

    if len(chapters) < 3 or chapters[0].start_seconds != 0:
        return []
    for previous, current in pairwise(chapters):
        if current.start_seconds - previous.start_seconds < 10:
            return []
    return chapters
