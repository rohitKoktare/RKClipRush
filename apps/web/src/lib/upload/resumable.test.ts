import { describe, expect, it } from "vitest";
import { CHUNK_BYTES, formatEta, pickResumable, shouldRetryUpload, SpeedMeter } from "./resumable";

const prev = (objectName: string, size: number | null, creationTime: string) => ({
  metadata: { objectName },
  size,
  creationTime,
});

describe("pickResumable", () => {
  it("picks the newest unfinished upload in this project's folder", () => {
    const list = [
      prev("org/p1/a.mp4", 100, "2026-11-29T10:00:00Z"),
      prev("org/p1/b.mp4", 100, "2026-11-29T11:00:00Z"),
      prev("org/p2/c.mp4", 100, "2026-11-29T12:00:00Z"),
    ];
    expect(pickResumable(list, "org/p1/", 100)?.metadata.objectName).toBe("org/p1/b.mp4");
  });

  it("ignores other projects and files of a different size", () => {
    expect(pickResumable([prev("org/p2/c.mp4", 100, "x")], "org/p1/", 100)).toBeNull();
    expect(pickResumable([prev("org/p1/c.mp4", 99, "x")], "org/p1/", 100)).toBeNull();
    expect(pickResumable([], "org/p1/", 100)).toBeNull();
  });
});

describe("formatEta", () => {
  it.each([
    [0, 10, ""],
    [100, 0, ""],
    [450, 10, "45 s left"],
    [6000, 50, "2 min left"],
    [36_000, 4, "2.5 h left"],
  ])("%d bytes at %d B/s -> %s", (left, speed, expected) => {
    expect(formatEta(left, speed)).toBe(expected);
  });
});

describe("SpeedMeter", () => {
  it("measures bytes per second over recent progress", () => {
    const meter = new SpeedMeter(8000);
    expect(meter.add(0, 0)).toBe(0);
    expect(meter.add(5_000_000, 1000)).toBe(5_000_000);
    expect(meter.add(10_000_000, 2000)).toBe(5_000_000);
  });

  it("forgets old samples so a stall shows up", () => {
    const meter = new SpeedMeter(2000);
    meter.add(0, 0);
    meter.add(10_000_000, 1000);
    expect(meter.add(10_000_000, 10_000)).toBeLessThan(2_000_000);
  });
});

it("uses the chunk size Supabase requires", () => {
  expect(CHUNK_BYTES).toBe(6 * 1024 * 1024);
});

describe("shouldRetryUpload", () => {
  it("retries network failures and server errors, even while offline", () => {
    expect(shouldRetryUpload(undefined)).toBe(true); // no response at all
    expect(shouldRetryUpload(0)).toBe(true);
    expect(shouldRetryUpload(502)).toBe(true);
    expect(shouldRetryUpload(409)).toBe(true); // offset mismatch: tus re-checks and continues
  });

  it("does not retry definite refusals", () => {
    expect(shouldRetryUpload(401)).toBe(false);
    expect(shouldRetryUpload(403)).toBe(false);
    expect(shouldRetryUpload(413)).toBe(false);
  });
});
