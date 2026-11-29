"use client";

import { useTransition } from "react";
import { useRouter } from "next/navigation";
import { CheckIcon, RotateCcwIcon, XIcon } from "lucide-react";
import { toast } from "sonner";
import type { ReviewStatus } from "@cliprush/shared-types";
import { reviewHighlight } from "@/app/(app)/projects/[projectId]/highlights/actions";
import { Button } from "@/components/ui/button";

/** Approve / Reject a detected moment; once reviewed, Undo puts it back to pending. */
export function ReviewButtons({
  candidateId,
  status,
  disabledReason,
}: {
  candidateId: string;
  status: ReviewStatus;
  disabledReason?: string;
}) {
  const router = useRouter();
  const [busy, startTransition] = useTransition();
  const set = (next: ReviewStatus) =>
    startTransition(async () => {
      const result = await reviewHighlight({ candidateId, status: next });
      if (!result.ok) {
        toast.error(result.error);
        return;
      }
      router.refresh();
    });
  const disabled = busy || Boolean(disabledReason);

  if (status !== "pending") {
    return (
      <Button size="sm" variant="ghost" disabled={disabled} onClick={() => set("pending")} title={disabledReason}>
        <RotateCcwIcon data-icon="inline-start" /> Undo
      </Button>
    );
  }
  return (
    <>
      <Button size="sm" variant="secondary" disabled={disabled} onClick={() => set("approved")} title={disabledReason}>
        <CheckIcon data-icon="inline-start" /> Approve
      </Button>
      <Button size="sm" variant="ghost" disabled={disabled} onClick={() => set("rejected")} title={disabledReason}>
        <XIcon data-icon="inline-start" /> Reject
      </Button>
    </>
  );
}
