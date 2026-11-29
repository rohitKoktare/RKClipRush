"""Public Video Discovery: clustering comment timestamps and scoring candidates.

The score measures *audience interest* in a moment, taken from public comments
and chapters. It is not proof that the moment is visually exciting. Candidates
are unverified until an authorised video file is analysed.

Signals (weights are configurable hypotheses, snapshotted onto every result):
  mentions     comments naming the moment (max 3 per commenter, so spam cannot win)
  engagement   likes and replies on those comments
  independence distinct commenters naming it
  chapters     the moment falls in a chapter whose title sounds interesting
  keywords     share of those comments using words like "insane" or "funny"

A signal with no data (e.g. a video without chapters) is excluded and the
remaining weights are re-normalised; it is never scored as zero.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from app.discovery.timestamps import Chapter

SCORING_VERSION = "discovery-v1"

DEFAULT_WEIGHTS: Mapping[str, float] = {
    "mentions": 0.35,
    "engagement": 0.20,
    "independence": 0.25,
    "chapters": 0.10,
    "keywords": 0.10,
}

# Saturation constants: score = x / (x + k), so 'k' mentions give 0.5.
MENTION_K = 5.0
ENGAGEMENT_K = 50.0
INDEPENDENCE_K = 4.0
MAX_MENTIONS_PER_AUTHOR = 3

_EXCITED = re.compile(
    r"\b(insane|crazy|epic|wow|omg|no way|best|funny|hilarious|lol|lmao|haha|legendary|"
    r"clutch|unreal|wild|goated|peak)\b|😂|🤣|🔥|😱|💀",
    re.IGNORECASE,
)

_CATEGORY_HINTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("car_crash", re.compile(r"\b(crash|crashed|wreck|wrecked|collision)\b", re.IGNORECASE)),
    ("police_chase", re.compile(r"\b(chase|cops?|police|wanted|pursuit)\b", re.IGNORECASE)),
    ("explosion", re.compile(r"\b(explo\w*|boom|blew up|blow up|bomb)\b", re.IGNORECASE)),
    ("combat", re.compile(r"\b(shoot\w*|fight\w*|gun\w*|kill\w*|boss)\b", re.IGNORECASE)),
    ("funny_npc", re.compile(r"\b(funny|hilarious|lol|lmao|haha|npc)\b|😂|🤣", re.IGNORECASE)),
)

SNIPPET_CHARS = 120


@dataclass(frozen=True, slots=True)
class Mention:
    """One comment naming a timestamp. No author name is kept, only an opaque id."""

    author: str
    seconds: int
    likes: int
    replies: int
    text: str


@dataclass(frozen=True, slots=True)
class Candidate:
    start_seconds: float
    end_seconds: float
    peak_seconds: int
    category: str
    mentions: int
    distinct_authors: int
    likes: int
    final_score: float
    coverage: float
    breakdown: dict[str, float | None]
    snippets: list[str]
    chapter: str | None = None
    weights: dict[str, float] = field(default_factory=dict)


def cluster_mentions(mentions: Sequence[Mention], window_seconds: int = 30) -> list[list[Mention]]:
    """Groups mentions so that each cluster spans at most `window_seconds`.

    Twenty people naming the same incident become one cluster, not twenty
    results. Greedy and deterministic: a cluster is anchored at its earliest mention.
    """
    if window_seconds < 1:
        raise ValueError("window_seconds must be >= 1")
    clusters: list[list[Mention]] = []
    for mention in sorted(mentions, key=lambda m: m.seconds):
        if clusters and mention.seconds - clusters[-1][0].seconds <= window_seconds:
            clusters[-1].append(mention)
        else:
            clusters.append([mention])
    return clusters


def _saturate(value: float, k: float) -> float:
    return value / (value + k) if value > 0 else 0.0


def _chapter_for(seconds: int, chapters: Sequence[Chapter]) -> Chapter | None:
    current: Chapter | None = None
    for chapter in chapters:
        if chapter.start_seconds <= seconds:
            current = chapter
        else:
            break
    return current


# A category is only suggested when at least this share of the comments (or the
# chapter title) point to it; one stray "lol" must not label a moment.
CATEGORY_MIN_SHARE = 0.4


def guess_category(texts: Sequence[str], chapter_title: str | None = None) -> str:
    """Tentative label from what commenters wrote. Unverified, never a model output.

    Counts the comments that use each category's words, and picks the category
    only if a clear share of the comments agree. Otherwise "other".
    """
    sources = [*texts, *([chapter_title] if chapter_title else [])]
    if not sources:
        return "other"
    shares = [
        (name, sum(1 for t in sources if pattern.search(t)) / len(sources))
        for name, pattern in _CATEGORY_HINTS
    ]
    name, share = max(shares, key=lambda item: item[1])
    return name if share >= CATEGORY_MIN_SHARE else "other"


def _snippet(text: str) -> str:
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= SNIPPET_CHARS else one_line[: SNIPPET_CHARS - 1] + "…"


def score_cluster(
    cluster: Sequence[Mention],
    chapters: Sequence[Chapter],
    duration_seconds: float,
    weights: Mapping[str, float] = DEFAULT_WEIGHTS,
) -> Candidate:
    per_author = Counter(m.author for m in cluster)
    capped_mentions = sum(min(count, MAX_MENTIONS_PER_AUTHOR) for count in per_author.values())
    distinct = len(per_author)
    likes = sum(m.likes + m.replies for m in cluster)
    peak = int(statistics.median(m.seconds for m in cluster))
    chapter = _chapter_for(peak, chapters)

    chapter_score: float | None = None
    if chapters:
        title_hits = bool(chapter and (_EXCITED.search(chapter.title) or _has_category(chapter.title)))
        chapter_score = 1.0 if title_hits else 0.0

    excited = sum(1 for m in cluster if _EXCITED.search(m.text))
    breakdown: dict[str, float | None] = {
        "mentions": _saturate(capped_mentions, MENTION_K),
        "engagement": _saturate(likes, ENGAGEMENT_K),
        "independence": _saturate(distinct, INDEPENDENCE_K),
        "chapters": chapter_score,
        "keywords": excited / len(cluster),
    }

    available = {k: v for k, v in breakdown.items() if v is not None}
    available_weight = sum(weights[k] for k in available)
    total_weight = sum(weights.values())
    final = sum(v * weights[k] for k, v in available.items()) / available_weight
    texts = [m.text for m in cluster]

    # About 30 s around the moment: people name it at or just after it starts.
    start = max(0.0, peak - 10.0)
    end = min(duration_seconds, start + 30.0)
    start = max(0.0, min(start, end - 30.0)) if end - start < 30 else start

    top = sorted(cluster, key=lambda m: (m.likes + m.replies, len(m.text)), reverse=True)[:3]
    return Candidate(
        start_seconds=round(start, 1),
        end_seconds=round(end, 1),
        peak_seconds=peak,
        category=guess_category(texts, chapter.title if chapter else None),
        mentions=len(cluster),
        distinct_authors=distinct,
        likes=likes,
        final_score=round(final, 4),
        coverage=round(available_weight / total_weight, 4),
        breakdown={k: (round(v, 4) if v is not None else None) for k, v in breakdown.items()},
        snippets=[_snippet(m.text) for m in top],
        chapter=chapter.title if chapter else None,
        weights=dict(weights),
    )


def _has_category(title: str) -> bool:
    return any(pattern.search(title) for _, pattern in _CATEGORY_HINTS)


def discover_moments(
    mentions: Sequence[Mention],
    chapters: Sequence[Chapter],
    duration_seconds: float,
    *,
    window_seconds: int = 30,
    min_distinct_authors: int = 2,
    limit: int = 15,
    weights: Mapping[str, float] = DEFAULT_WEIGHTS,
) -> list[Candidate]:
    """Ranked candidates, strongest first.

    A moment needs at least `min_distinct_authors` different commenters, so a
    single comment never becomes a "highlight".
    """
    candidates = [
        score_cluster(cluster, chapters, duration_seconds, weights)
        for cluster in cluster_mentions(mentions, window_seconds)
    ]
    kept = [c for c in candidates if c.distinct_authors >= min_distinct_authors]
    kept.sort(key=lambda c: (c.final_score, c.mentions, -c.peak_seconds), reverse=True)
    return kept[:limit]
