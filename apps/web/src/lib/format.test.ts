import { describe, expect, it } from "vitest";
import { formatDateTime, formatScore, formatTimestamp } from "./format";

describe("formatTimestamp", () => {
  it.each([
    [0, "0:00"],
    [59.9, "0:59"],
    [61, "1:01"],
    [3599, "59:59"],
    [3600, "1:00:00"],
    [7384, "2:03:04"],
  ])("%s -> %s", (input, expected) => {
    expect(formatTimestamp(input)).toBe(expected);
  });

  it("handles invalid input", () => {
    expect(formatTimestamp(-1)).toBe("--:--");
    expect(formatTimestamp(Number.NaN)).toBe("--:--");
  });
});

describe("formatScore", () => {
  it("renders 0-100", () => {
    expect(formatScore(0.754)).toBe("75");
    expect(formatScore(0)).toBe("0");
  });

  it("renders unavailable scores as a dash, not zero", () => {
    expect(formatScore(null)).toBe("—");
  });
});

describe("formatDateTime", () => {
  it("formats in UTC", () => {
    expect(formatDateTime("2026-11-20T09:05:00Z")).toBe("20 Nov 2026, 09:05 UTC");
  });

  it("handles invalid dates", () => {
    expect(formatDateTime("nope")).toBe("—");
  });
});
