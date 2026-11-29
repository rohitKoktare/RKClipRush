import { describe, expect, it } from "vitest";
import type { CaptionSegment } from "@cliprush/shared-types";
import { captionAt, evenWords, newSegment, shiftSegments, withText, withTimes } from "./segments";

const seg: CaptionSegment = {
  start: 1,
  end: 3,
  text: "no way he jumped",
  words: [
    { word: "no", start: 1, end: 1.4 },
    { word: "way", start: 1.4, end: 1.8 },
    { word: "he", start: 1.8, end: 2.2 },
    { word: "jumped", start: 2.2, end: 3 },
  ],
};

describe("evenWords", () => {
  it("spreads words across the range", () => {
    expect(evenWords("a b c", 0, 3)).toEqual([
      { word: "a", start: 0, end: 1 },
      { word: "b", start: 1, end: 2 },
      { word: "c", start: 2, end: 3 },
    ]);
  });

  it("handles empty text and empty ranges", () => {
    expect(evenWords("   ", 0, 1)).toEqual([]);
    expect(evenWords("a", 2, 2)).toEqual([]);
  });
});

describe("shiftSegments", () => {
  it("moves captions earlier when the clip starts later", () => {
    const [shifted] = shiftSegments([seg], 0.5, 30);
    expect(shifted?.start).toBe(0.5);
    expect(shifted?.words[0]).toEqual({ word: "no", start: 0.5, end: 0.9 });
  });

  it("clamps captions that begin before the new start and drops ones that end before it", () => {
    const shifted = shiftSegments([seg], 2, 30);
    expect(shifted).toHaveLength(1);
    expect(shifted[0]?.start).toBe(0);
    // "he" overlaps the new start by 0.2 s, so it is kept and clamped; "no" and "way" are gone.
    expect(shifted[0]?.words.map((w) => w.word)).toEqual(["he", "jumped"]);
    expect(shifted[0]?.words[0]).toEqual({ word: "he", start: 0, end: 0.2 });
    expect(shiftSegments([seg], 5, 30)).toEqual([]);
  });

  it("drops captions beyond the clip's end", () => {
    expect(shiftSegments([seg], -30, 30)).toEqual([]);
    expect(shiftSegments([seg], -2, 3)).toEqual([]); // would start exactly at the clip's end
  });

  it("round-trips a shift and its inverse", () => {
    const back = shiftSegments(shiftSegments([seg], -1, 60), 1, 60);
    expect(back[0]?.start).toBe(seg.start);
    expect(back[0]?.words[3]?.end).toBe(3);
  });
});

describe("withText", () => {
  it("re-times words after an edit", () => {
    const edited = withText(seg, "unbelievable");
    expect(edited.text).toBe("unbelievable");
    expect(edited.words).toEqual([{ word: "unbelievable", start: 1, end: 3 }]);
  });
});

describe("captionAt", () => {
  const segments = [seg];

  it("shows nothing outside a caption", () => {
    expect(captionAt(segments, 0.5, 3)).toBeNull();
    expect(captionAt(segments, 3.5, 3)).toBeNull();
  });

  it("chunks lines like the renderer and marks the spoken word", () => {
    expect(captionAt(segments, 1.5, 3)).toEqual({ words: ["no", "way", "he"], current: 1 });
    expect(captionAt(segments, 2.5, 3)).toEqual({ words: ["jumped"], current: 0 });
  });

  it("keeps the line up between words", () => {
    const gap: CaptionSegment[] = [
      { start: 0, end: 4, text: "a b", words: [{ word: "a", start: 0, end: 1 }, { word: "b", start: 2, end: 3 }] },
    ];
    expect(captionAt(gap, 1.5, 4)).toEqual({ words: ["a", "b"], current: -1 });
  });

  it("falls back to even timing when a segment has no words", () => {
    const plain: CaptionSegment[] = [{ start: 0, end: 2, text: "hello world", words: [] }];
    expect(captionAt(plain, 1.5, 4)).toEqual({ words: ["hello", "world"], current: 1 });
  });
});

describe("newSegment", () => {
  it("starts at the beginning when there are no captions", () => {
    expect(newSegment([], 20)).toEqual({ start: 0, end: 3, text: "", words: [], voiced: true });
  });

  it("goes after the last caption and stays inside the clip", () => {
    const next = newSegment([{ start: 0, end: 18.5, text: "x", words: [] }], 20);
    expect(next).toEqual({ start: 18.5, end: 20, text: "", words: [], voiced: true });
  });

  it("returns null when there is no room left", () => {
    expect(newSegment([{ start: 0, end: 19.9, text: "x", words: [] }], 20)).toBeNull();
  });
});

describe("withTimes", () => {
  it("clamps to the clip and re-spaces words", () => {
    const moved = withTimes({ start: 0, end: 1, text: "a b", words: [] }, -5, 99, 10);
    expect(moved.start).toBe(0);
    expect(moved.end).toBe(10);
    expect(moved.words.map((w) => w.end)).toEqual([5, 10]);
  });

  it("keeps a caption at least 0.1 s long", () => {
    const tiny = withTimes({ start: 0, end: 1, text: "a", words: [] }, 4, 3, 10);
    expect(tiny.end - tiny.start).toBeCloseTo(0.1, 5);
  });
});
