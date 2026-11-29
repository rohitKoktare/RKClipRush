from __future__ import annotations

import pytest

from app.discovery.scoring import (
    DEFAULT_WEIGHTS,
    Mention,
    cluster_mentions,
    discover_moments,
    guess_category,
    score_cluster,
)
from app.discovery.timestamps import Chapter, extract_timestamps, parse_chapters


# -- timestamps ---------------------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("That crash at 12:45 😂", [765]),
        ("Best moment starts at 34:20", [2060]),
        ("Watch what happens at 1:12:30", [4350]),
        ("0:05 and 0:05 again", [5]),
        ("12:45 then 34:20 and 1:02:03", [765, 2060, 3723]),
        ("(5:32) insane", [332]),
        ("5:32-5:40", [332, 340]),
    ],
)
def test_extract_timestamps(text: str, expected: list[int]) -> None:
    assert extract_timestamps(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Meet me at 10:30 pm",
        "10:30PM works",
        "score was 3:2",
        "ratio 16:9:1",
        "version 1.12:45",
        "no numbers here",
        "",
    ],
)
def test_extract_ignores_non_timestamps(text: str) -> None:
    assert extract_timestamps(text) == []


def test_extract_drops_timestamps_beyond_duration() -> None:
    assert extract_timestamps("at 12:45 and 3:00:00", duration_seconds=3600) == [765]


DESCRIPTION = """GTA 6 gameplay, full stream!

0:00 Intro
05:30 Police chase through the city
00:20:10 Funny NPC argument
1:02:00 Boss fight

Follow me on socials"""


def test_parse_chapters() -> None:
    chapters = parse_chapters(DESCRIPTION, duration_seconds=7200)
    assert chapters == [
        Chapter(0, "Intro"),
        Chapter(330, "Police chase through the city"),
        Chapter(1210, "Funny NPC argument"),
        Chapter(3720, "Boss fight"),
    ]


@pytest.mark.parametrize(
    "description",
    [
        "5:00 Start\n10:00 Middle\n15:00 End",  # must begin at 0:00
        "0:00 Intro\n1:00 Only two",  # fewer than 3 chapters
        "0:00 A\n0:05 B\n1:00 C",  # a chapter shorter than 10 s
        "no chapters at all",
    ],
)
def test_invalid_chapter_lists_are_ignored(description: str) -> None:
    assert parse_chapters(description) == []


# -- clustering --------------------------------------------------------------------
def m(author: str, seconds: int, likes: int = 0, text: str = "insane") -> Mention:
    return Mention(author=author, seconds=seconds, likes=likes, replies=0, text=text)


def test_nearby_mentions_form_one_cluster() -> None:
    mentions = [m(f"u{i}", 765 + i) for i in range(20)] + [m("x", 2060), m("y", 2065)]
    clusters = cluster_mentions(mentions, window_seconds=30)
    assert [len(c) for c in clusters] == [20, 2]


def test_cluster_window_is_anchored_and_bounded() -> None:
    mentions = [m(f"u{i}", i * 20) for i in range(5)]  # 0, 20, 40, 60, 80
    clusters = cluster_mentions(mentions, window_seconds=30)
    assert [[x.seconds for x in c] for c in clusters] == [[0, 20], [40, 60], [80]]


def test_cluster_rejects_bad_window() -> None:
    with pytest.raises(ValueError):
        cluster_mentions([], 0)


# -- scoring -----------------------------------------------------------------------
def test_more_independent_mentions_score_higher() -> None:
    small = [m("a", 100), m("b", 101)]
    big = [m(f"u{i}", 100 + i % 5, likes=10) for i in range(25)]
    assert score_cluster(big, [], 7200).final_score > score_cluster(small, [], 7200).final_score


def test_one_commenter_spamming_cannot_beat_many_people() -> None:
    spam = [m("same", 100 + i) for i in range(30)]
    crowd = [m(f"u{i}", 100) for i in range(6)]
    spam_score = score_cluster(spam, [], 7200)
    crowd_score = score_cluster(crowd, [], 7200)
    assert spam_score.distinct_authors == 1
    assert crowd_score.final_score > spam_score.final_score


def test_missing_chapters_are_excluded_not_zeroed() -> None:
    cluster = [m(f"u{i}", 100) for i in range(5)]
    without = score_cluster(cluster, [], 7200)
    assert without.breakdown["chapters"] is None
    assert without.coverage == pytest.approx(0.9)
    # Re-normalised: with all other signals at 1.0 the score would still reach 1.0.
    strong = score_cluster([m(f"u{i}", 100, likes=10_000) for i in range(500)], [], 7200)
    assert strong.final_score > 0.9


def test_chapter_context_raises_score_and_is_reported() -> None:
    cluster = [m(f"u{i}", 340) for i in range(5)]
    chapters = [Chapter(0, "Intro"), Chapter(330, "Police chase"), Chapter(900, "Outro")]
    with_chapter = score_cluster(cluster, chapters, 7200)
    assert with_chapter.chapter == "Police chase"
    assert with_chapter.breakdown["chapters"] == 1.0
    assert with_chapter.coverage == pytest.approx(1.0)


def test_candidate_window_is_about_30_seconds_and_inside_the_video() -> None:
    early = score_cluster([m("a", 3), m("b", 4)], [], 600)
    assert early.start_seconds == 0 and early.end_seconds == 30
    late = score_cluster([m("a", 598), m("b", 599)], [], 600)
    assert late.end_seconds == 600 and late.start_seconds == 570


def test_weights_are_returned_with_the_candidate() -> None:
    candidate = score_cluster([m("a", 10), m("b", 11)], [], 600)
    assert candidate.weights == dict(DEFAULT_WEIGHTS)


def test_discover_requires_multiple_commenters_and_ranks() -> None:
    mentions = [
        *[m(f"a{i}", 765 + i % 6, likes=5, text="insane crash 😂") for i in range(20)],
        *[m(f"b{i}", 2060 + i, text="chase") for i in range(4)],
        m("loner", 5000, likes=999, text="wow"),
    ]
    found = discover_moments(mentions, [], 7200)
    assert [c.peak_seconds for c in found] == [767, 2061]
    assert found[0].final_score > found[1].final_score
    assert all(c.distinct_authors >= 2 for c in found)


def test_discover_limits_results() -> None:
    mentions = [m(f"u{i}_{j}", i * 100, text="wow") for i in range(30) for j in range(3)]
    assert len(discover_moments(mentions, [], 10_000, limit=5)) == 5


@pytest.mark.parametrize(
    ("texts", "category"),
    [
        (["that crash 😂", "huge crash"], "car_crash"),
        (["the cops chase him"], "police_chase"),
        (["massive explosion boom"], "explosion"),
        (["nice moment"], "other"),
    ],
)
def test_category_is_a_tentative_guess_from_comments(texts: list[str], category: str) -> None:
    assert guess_category(texts) == category


def test_snippets_are_short_and_contain_no_author() -> None:
    long_text = "x" * 500
    candidate = score_cluster([m("a", 10, likes=3, text=long_text), m("b", 11, text="hi")], [], 600)
    assert all(len(s) <= 120 for s in candidate.snippets)
    assert not any(s == "a" for s in candidate.snippets)


def test_one_stray_word_does_not_label_a_moment() -> None:
    texts = ["12:45 lol", "12:45 wow", "12:45 insane", "12:45 best part", "12:45 so good"]
    assert guess_category(texts) == "other"


def test_category_needs_a_clear_share_of_comments() -> None:
    texts = ["crash!", "what a crash", "huge wreck", "wow", "nice"]
    assert guess_category(texts) == "car_crash"  # 3 of 5 comments


def test_comments_listing_many_timestamps_are_ignored() -> None:
    from app.jobs.discovery_job import comments_to_mentions
    from app.youtube.google_api import PublicComment

    lst = PublicComment("spam", "1:00 2:00 3:00 4:00 5:00 6:00 great stream", 5, 0)
    real = PublicComment("fan", "that crash at 1:00", 5, 0)
    mentions = comments_to_mentions([lst, real], 3600)
    assert [m.author for m in mentions] == ["fan"]
