import { describe, expect, it } from "vitest";
import { reviewHighlightRequestSchema } from "./highlights";

const ID = "4f1c2b9e-8a5d-4c3e-9f1a-2b3c4d5e6f70";

describe("reviewHighlightRequestSchema", () => {
  it.each(["approved", "rejected", "pending"])("accepts %s", (status) => {
    expect(reviewHighlightRequestSchema.safeParse({ candidateId: ID, status }).success).toBe(true);
  });

  it("rejects unknown statuses and bad ids", () => {
    expect(reviewHighlightRequestSchema.safeParse({ candidateId: ID, status: "maybe" }).success).toBe(false);
    expect(reviewHighlightRequestSchema.safeParse({ candidateId: "x", status: "approved" }).success).toBe(false);
  });
});
