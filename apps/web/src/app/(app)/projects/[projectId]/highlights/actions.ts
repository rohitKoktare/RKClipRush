"use server";

import { reviewHighlightRequestSchema, type ReviewHighlightRequest } from "@cliprush/api-contracts";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export type ReviewResult = { ok: true } | { ok: false; error: string };

/**
 * Approves or rejects a detected moment (or resets it to pending). Users may only change the
 * review columns (column grants) of candidates in their own organization (RLS).
 */
export async function reviewHighlight(input: ReviewHighlightRequest): Promise<ReviewResult> {
  const parsed = reviewHighlightRequestSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: "Invalid request." };
  const { candidateId, status } = parsed.data;

  const supabase = await createSupabaseServerClient();
  if (!supabase) return { ok: false, error: "Reviewing needs Supabase. Configure it first." };
  const { data: auth } = await supabase.auth.getUser();
  if (!auth.user) return { ok: false, error: "Your session has expired. Please sign in again." };

  const pending = status === "pending";
  const { data, error } = await supabase
    .from("highlight_candidates")
    .update({
      review_status: status,
      reviewed_by: pending ? null : auth.user.id,
      reviewed_at: pending ? null : new Date().toISOString(),
    })
    .eq("id", candidateId)
    .select("id");
  if (error) {
    console.error("reviewHighlight failed", error);
    return { ok: false, error: "Could not save the review." };
  }
  if (!data || data.length === 0) return { ok: false, error: "Moment not found." };
  return { ok: true };
}
