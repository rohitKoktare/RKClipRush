import { describe, expect, it } from "vitest";
import { createExportRequestSchema, MAX_EXPORT_CLIPS } from "./exports";

const id = (n: number) => `4f1c2b9e-8a5d-4c3e-9f1a-${String(n).padStart(12, "0")}`;

describe("createExportRequestSchema", () => {
  it("accepts one to fifty shorts", () => {
    expect(createExportRequestSchema.safeParse({ clipIds: [id(1)] }).success).toBe(true);
    expect(createExportRequestSchema.safeParse({ clipIds: Array.from({ length: MAX_EXPORT_CLIPS }, (_, i) => id(i)) }).success).toBe(true);
  });

  it("rejects none, too many and bad ids", () => {
    expect(createExportRequestSchema.safeParse({ clipIds: [] }).success).toBe(false);
    expect(createExportRequestSchema.safeParse({ clipIds: Array.from({ length: 51 }, (_, i) => id(i)) }).success).toBe(false);
    expect(createExportRequestSchema.safeParse({ clipIds: ["x"] }).success).toBe(false);
  });
});
