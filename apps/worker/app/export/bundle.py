"""Pieces of a ZIP export: file names and SRT caption files (pure, unit-tested)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any


def slug(title: str, fallback: str = "short") -> str:
    """A safe, readable file name part: lowercase letters, digits and dashes, at most 60 characters."""
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].strip("-")
    return s or fallback


def entry_names(titles: Iterable[str]) -> list[str]:
    """Numbered, unique base names in order: 01-bridge-escape, 02-tiger-attack, ..."""
    names: list[str] = []
    seen: set[str] = set()
    items = list(titles)
    width = max(2, len(str(len(items))))
    for i, title in enumerate(items, start=1):
        base = f"{i:0{width}d}-{slug(title)}"
        while base in seen:
            base += "-x"
        seen.add(base)
        names.append(base)
    return names


def _srt_time(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def srt(rows: Iterable[Mapping[str, Any]]) -> str:
    """SRT subtitles from caption rows (times relative to the short). Empty lines are skipped."""
    blocks: list[str] = []
    for row in sorted(rows, key=lambda r: float(r["start_seconds"])):
        text = " ".join(str(row.get("text") or "").split())
        start, end = float(row["start_seconds"]), float(row["end_seconds"])
        if not text or end <= start:
            continue
        blocks.append(f"{len(blocks) + 1}\n{_srt_time(start)} --> {_srt_time(end)}\n{text}\n")
    return "\n".join(blocks)
