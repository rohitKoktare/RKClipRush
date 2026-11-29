import { describe, expect, it } from "vitest";
import { applyDurationPreset, clampTrim, editingWindow, MIN_CLIP_SECONDS } from "./clip-editing";

describe("editingWindow", () => {
  it("pads the clip and clamps at 0", () => {
    expect(editingWindow([10, 40], null)).toEqual([0, 70]);
  });

  it("clamps at the source duration", () => {
    expect(editingWindow([100, 130], 140)).toEqual([70, 140]);
  });
});

describe("clampTrim", () => {
  const window = [0, 200] as const;

  it("accepts a valid move", () => {
    expect(clampTrim([10, 40], [12, 40], window, 60)).toEqual([12, 40]);
  });

  it("drags the end along when the start handle would exceed the max length", () => {
    expect(clampTrim([10, 40], [10, 90], window, 30)).toEqual([60, 90]);
    expect(clampTrim([10, 40], [5, 40], window, 30)).toEqual([5, 35]);
  });

  it("enforces the minimum length", () => {
    const [s, e] = clampTrim([10, 40], [39, 40], window, 60);
    expect(e - s).toBe(MIN_CLIP_SECONDS);
  });

  it("stays inside the window", () => {
    expect(clampTrim([0, 30], [-5, 30], window, 60)).toEqual([0, 30]);
    expect(clampTrim([170, 200], [170, 230], window, 60)).toEqual([170, 200]);
  });
});

describe("applyDurationPreset", () => {
  it("keeps the start and sets the length", () => {
    expect(applyDurationPreset([10, 20], 30, [0, 200])).toEqual([10, 40]);
  });

  it("shifts back when the preset would overflow the window", () => {
    expect(applyDurationPreset([180, 190], 30, [0, 200])).toEqual([170, 200]);
  });
});
