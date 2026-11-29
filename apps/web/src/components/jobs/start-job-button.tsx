"use client";

import { useState, useTransition, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { Loader2Icon } from "lucide-react";
import { toast } from "sonner";
import type { UserStartableJobType } from "@cliprush/api-contracts";
import { startProjectJob } from "@/app/(app)/projects/[projectId]/actions";
import { Button } from "@/components/ui/button";

export function StartJobButton({
  projectId,
  type,
  targetId,
  label,
  icon,
  disabledReason,
  variant = "secondary",
}: {
  projectId: string;
  type: UserStartableJobType;
  /** The source video or clip this job works on (media jobs). */
  targetId?: string;
  label: string;
  /** A rendered icon element. Components (functions) cannot be passed from Server Components. */
  icon?: ReactNode;
  /** When set, the button is disabled and this explains why. */
  disabledReason?: string;
  variant?: "default" | "secondary" | "outline";
}) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  // One id per mounted button: a double-click maps to the same idempotency key.
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());

  const onClick = () =>
    startTransition(async () => {
      const result = await startProjectJob({ projectId, type, requestId, targetId });
      if (!result.ok) {
        toast.error(result.error);
        return;
      }
      if (result.existing) toast.info("Already running. Showing its progress.");
      else if (!result.dispatched) toast.warning("Queued. The worker is unreachable right now; it will start when it's back.");
      else toast.success("Started.");
      setRequestId(crypto.randomUUID());
      router.refresh();
    });

  return (
    <div className="flex flex-col gap-1">
      <Button type="button" variant={variant} size="sm" onClick={onClick} disabled={pending || Boolean(disabledReason)}>
        {pending ? <Loader2Icon className="animate-spin" data-icon="inline-start" /> : icon}
        {label}
      </Button>
      {disabledReason ? <span className="text-xs text-muted-foreground">{disabledReason}</span> : null}
    </div>
  );
}
