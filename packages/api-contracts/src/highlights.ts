import { z } from "zod";
import { REVIEW_STATUSES } from "@cliprush/shared-types";

/** Approve or reject a detected moment, or put it back to pending. */
export const reviewHighlightRequestSchema = z.object({
  candidateId: z.uuid(),
  status: z.enum(REVIEW_STATUSES),
});
export type ReviewHighlightRequest = z.infer<typeof reviewHighlightRequestSchema>;
