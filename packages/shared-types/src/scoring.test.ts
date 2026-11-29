import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { SignalType } from "./enums";
import { computeHighlightScore, DEFAULT_SIGNAL_WEIGHTS, type SignalInputs } from "./scoring";

interface Vector {
  name: string;
  inputs: SignalInputs;
  expected: { finalScore: number | null; coverage: number };
}

const fixture = JSON.parse(
  readFileSync(new URL("../fixtures/scoring-vectors.json", import.meta.url), "utf8"),
) as { weights: Record<SignalType, number>; cases: Vector[] };

describe("computeHighlightScore (shared vectors)", () => {
  it("uses the same default weights as the fixture", () => {
    expect(fixture.weights).toEqual(DEFAULT_SIGNAL_WEIGHTS);
  });

  it.each(fixture.cases)("$name", ({ inputs, expected }) => {
    const result = computeHighlightScore(inputs, fixture.weights);
    if (expected.finalScore === null) {
      expect(result.finalScore).toBeNull();
    } else {
      expect(result.finalScore).toBeCloseTo(expected.finalScore, 9);
    }
    expect(result.coverage).toBeCloseTo(expected.coverage, 9);
  });
});

describe("computeHighlightScore", () => {
  it("effective weights of available signals sum to 1", () => {
    const result = computeHighlightScore({ visual_excitement: 0.5, dialogue_context: 0.2 });
    const sum = result.signals.reduce((acc, s) => acc + s.effectiveWeight, 0);
    expect(sum).toBeCloseTo(1, 12);
    expect(result.signals.find((s) => s.signal === "replay_intensity")?.effectiveWeight).toBe(0);
  });

  it("rejects out-of-range scores", () => {
    expect(() => computeHighlightScore({ audio_excitement: 1.2 })).toThrow(RangeError);
  });

  it("rejects negative weights", () => {
    expect(() =>
      computeHighlightScore({ audio_excitement: 0.5 }, { ...DEFAULT_SIGNAL_WEIGHTS, audio_excitement: -1 }),
    ).toThrow(RangeError);
  });
});
