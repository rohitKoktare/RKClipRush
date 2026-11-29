import { describe, expect, it } from "vitest";
import { enqueueJobRequestSchema } from "./jobs";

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
