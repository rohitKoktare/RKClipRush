from __future__ import annotations

import re

import pytest

from app.captions.ass import (
    CaptionStyle,
    Segment,
    Word,
    ass_color,
    ass_time,
    build_ass,
    chunk_words,
    escape_text,
    even_words,
    merge_style,
)

WORDS = [
    Word("No", 0.0, 0.3),
    Word("way", 0.3, 0.6),
    Word("he", 0.6, 0.8),
    Word("jumped", 0.8, 1.3),
    Word("it", 1.3, 1.5),
]
SEGMENT = Segment(0.0, 1.5, "No way he jumped it", WORDS)


def dialogues(doc: str) -> list[str]:
    return [line for line in doc.splitlines() if line.startswith("Dialogue:")]


def text_of(line: str) -> str:
    """The Text field: the 10th comma-separated column of a Dialogue line."""
    return line.split(",", 9)[9]


def style_line(doc: str) -> list[str]:
    return (
        next(line for line in doc.splitlines() if line.startswith("Style:"))
        .removeprefix("Style: ")
        .split(",")
    )


def test_colour_conversion_is_bgr_with_alpha() -> None:
    assert ass_color("#FACC15") == "&H0015CCFA"
    assert ass_color("#000000", alpha=255) == "&HFF000000"


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(0, "0:00:00.00"), (1.5, "0:00:01.50"), (61.234, "0:01:01.23"), (3725.0, "1:02:05.00")],
)
def test_ass_time(seconds: float, text: str) -> None:
    assert ass_time(seconds) == text


def test_escape_removes_override_blocks_and_breaks() -> None:
    cleaned = escape_text("a {\\b1}evil{\\fs99}\nline\\N")
    assert "{" not in cleaned and "}" not in cleaned and "\\" not in cleaned and "\n" not in cleaned
    assert escape_text("  spaced   out  ") == "spaced out"


def test_style_rejects_bad_values() -> None:
    with pytest.raises(ValueError):
        CaptionStyle.model_validate({"textColor": "red"})
    with pytest.raises(ValueError):
        CaptionStyle.model_validate({"fontSize": 5})


def test_clip_overrides_win_over_template() -> None:
    merged = merge_style({"fontSize": 84, "position": "middle", "textColor": "#ffffff"}, {"fontSize": 60})
    assert merged.font_size == 60 and merged.position == "middle" and merged.text_color == "#FFFFFF"


def test_chunking_respects_max_words() -> None:
    assert [len(c) for c in chunk_words(WORDS, 2)] == [2, 2, 1]


def test_even_words_covers_the_segment() -> None:
    words = even_words("one two three", 10.0, 13.0)
    assert [w.word for w in words] == ["one", "two", "three"]
    assert words[0].start == 10.0 and words[-1].end == pytest.approx(13.0)
    assert even_words("", 0, 1) == [] and even_words("x", 2, 2) == []


@pytest.mark.parametrize(
    ("position", "alignment", "margin"), [("top", "8", "269"), ("middle", "5", "0"), ("bottom", "2", "307")]
)
def test_position_maps_to_alignment_and_margin(position: str, alignment: str, margin: str) -> None:
    fields = style_line(build_ass([SEGMENT], CaptionStyle(position=position)))
    assert fields[18] == alignment and fields[21] == margin


def test_style_line_carries_size_outline_and_colours() -> None:
    style = CaptionStyle(
        font_size=84, outline_width=8, text_color="#FFFFFF", outline_color="#112233", font_weight=900
    )
    f = style_line(build_ass([SEGMENT], style))
    assert f[1] == "Inter" and f[2] == "84" and f[16] == "8"
    assert f[3] == "&H00FFFFFF" and f[5] == "&H00332211"
    assert f[7] == "-1"  # bold


def test_play_resolution_matches_the_output() -> None:
    doc = build_ass([SEGMENT], CaptionStyle())
    assert "PlayResX: 1080" in doc and "PlayResY: 1920" in doc


def test_plain_style_shows_lines_of_max_words() -> None:
    doc = build_ass([SEGMENT], CaptionStyle(animation="none", max_words_per_line=3))
    texts = [text_of(d) for d in dialogues(doc)]
    assert texts == ["No way he", "jumped it"]


def test_uppercase_applies() -> None:
    doc = build_ass([SEGMENT], CaptionStyle(uppercase=True, max_words_per_line=10))
    assert dialogues(doc)[0].endswith("NO WAY HE JUMPED IT")


def test_karaoke_uses_word_durations_and_swaps_colours() -> None:
    style = CaptionStyle(
        animation="karaoke", text_color="#FFFFFF", highlight_color="#A78BFA", max_words_per_line=10
    )
    doc = build_ass([SEGMENT], style)
    f = style_line(doc)
    assert f[3] == ass_color("#A78BFA") and f[4] == ass_color("#FFFFFF")  # sung vs unsung
    text = text_of(dialogues(doc)[0])
    assert [int(n) for n in re.findall(r"\\k(\d+)", text)] == [30, 30, 20, 50, 20]


def test_pop_reveals_word_by_word_and_stays_centred() -> None:
    doc = build_ass([SEGMENT], CaptionStyle(animation="pop", max_words_per_line=3, highlight_color="#FACC15"))
    events = dialogues(doc)
    assert len(events) == 5  # one state per word
    first, second = text_of(events[0]), text_of(events[1])
    assert r"\c&H0015CCFA" in first and r"\fscx118" in first
    assert "way" not in first  # not spoken yet, so not shown (keeps the visible line centred)
    assert second.startswith("No ") and "way" in second  # earlier words stay, current word highlighted
    # Each state hands over exactly when the next word starts.
    assert events[0].split(",")[2] == ass_time(0.3)


def test_segments_without_word_timing_still_render() -> None:
    doc = build_ass([Segment(2.0, 4.0, "hello big world")], CaptionStyle(max_words_per_line=10))
    assert dialogues(doc)[0].startswith("Dialogue: 0,0:00:02.00,0:00:04.00")


def test_untrusted_text_cannot_inject_ass_overrides() -> None:
    evil = Segment(0, 2, "x", [Word("{\\an8\\fs300}BIG", 0, 1), Word("a\\Nb", 1, 2)])
    for animation in ("none", "pop", "karaoke"):
        doc = build_ass([evil], CaptionStyle(animation=animation))
        for line in dialogues(doc):
            text = text_of(line)
            assert "\\an8" not in text and "\\fs300" not in text and "\\N" not in text


def test_minimum_on_screen_time_for_very_short_words() -> None:
    doc = build_ass([Segment(1.0, 1.05, "hi", [Word("hi", 1.0, 1.05)])], CaptionStyle())
    start, end = dialogues(doc)[0].split(",")[1:3]
    assert start == "0:00:01.00" and end == "0:00:01.30"


def test_filter_paths_are_escaped_for_both_parsing_levels() -> None:
    from app.media.ffmpeg import escape_filter_value

    # Windows drive colon: C\:/x in the graph string, which ffmpeg reads back as C:/x.
    assert escape_filter_value(r"C:\fonts") == r"C\\:/fonts"
    assert escape_filter_value("captions.ass") == "captions.ass"
    assert escape_filter_value("a,b;c[d]") == r"a\,b\;c\[d\]"
