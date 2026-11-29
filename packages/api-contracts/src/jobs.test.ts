import { describe, expect, it } from "vitest";
import { enqueueJobRequestSchema, scriptResultSchema, startProjectJobRequestSchema } from "./jobs";

const JOB_ID = "4f1c2b9e-8a5d-4c3e-9f1a-2b3c4d5e6f70";

describe("enqueueJobRequestSchema", () => {
  it("applies defaults", () => {
    const parsed = enqueueJobRequestSchema.parse({
      jobId: JOB_ID,
      type: "diagnostic",
      idempotencyKey: "diag-1",
    });
    expect(parsed.payload).toEqual({});
    expect(parsed.maxAttempts).toBe(3);
  });

  it("rejects unknown job types", () => {
    const result = enqueueJobRequestSchema.safeParse({
      jobId: JOB_ID,
      type: "download_youtube",
      idempotencyKey: "x",
    });
    expect(result.success).toBe(false);
  });
});

describe("script_generate requests", () => {
  const base = {
    projectId: "4f1c2b9e-8a5d-4c3e-9f1a-2b3c4d5e6f70",
    type: "script_generate",
    requestId: "4f1c2b9e-8a5d-4c3e-9f1a-2b3c4d5e6f71",
    targetId: "4f1c2b9e-8a5d-4c3e-9f1a-2b3c4d5e6f72",
  } as const;

  it("accepts a tone and an optional hint", () => {
    expect(startProjectJobRequestSchema.safeParse({ ...base, script: { tone: "funny", hint: "a tiger" } }).success).toBe(true);
    expect(startProjectJobRequestSchema.safeParse({ ...base, script: { tone: "hype" } }).success).toBe(true);
  });

  it("rejects unknown tones and very long hints", () => {
    expect(startProjectJobRequestSchema.safeParse({ ...base, script: { tone: "angry" } }).success).toBe(false);
    expect(startProjectJobRequestSchema.safeParse({ ...base, script: { tone: "hype", hint: "x".repeat(301) } }).success).toBe(false);
  });

  it("reads a drafted script result", () => {
    const result = { lines: [{ start: 0.3, end: 2, text: "Watch this" }], provider: "anthropic", model: "claude-opus-5-5" };
    expect(scriptResultSchema.parse(result).lines[0]?.text).toBe("Watch this");
    expect(scriptResultSchema.safeParse({ lines: "nope" }).success).toBe(false);
  });
});
