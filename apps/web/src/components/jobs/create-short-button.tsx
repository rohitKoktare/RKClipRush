"use client";

import { useTransition } from "react";
import { useRouter } from "next/navigation";
import { ClapperboardIcon, Loader2Icon } from "lucide-react";
import { toast } from "sonner";
import { createClip } from "@/app/(app)/projects/[projectId]/actions";
import { Button } from "@/components/ui/button";

/** Creates a short from a moment and opens it in the editor. */
export function CreateShortButton({
  projectId,
  sourceVideoId,
  startSeconds,
  endSeconds,
  candidateId,
  title,
  disabledReason,
}: {
  projectId: string;
  sourceVideoId: string | null;
  startSeconds: number;
  endSeconds?: number;
  candidateId?: string;
  title?: string;
  /** When set, the button is disabled and this explains why. */
  disabledReason?: string;
}) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const reason = disabledReason ?? (sourceVideoId ? undefined : "Upload and process a source video first.");

  return (
    <div className="flex flex-col gap-1">
      <Button
        type="button"
        size="sm"
        disabled={pending || Boolean(reason)}
        onClick={() =>
          startTransition(async () => {
            const result = await createClip({ projectId, sourceVideoId: sourceVideoId!, startSeconds, endSeconds, candidateId, title });
            if (!result.ok) {
              toast.error(result.error);
              return;
            }
            router.push(`/projects/${projectId}/clips/${result.clipId}`);
          })
        }
      >
        {pending ? <Loader2Icon className="animate-spin" data-icon="inline-start" /> : <ClapperboardIcon data-icon="inline-start" />}
        Create short
      </Button>
      {reason ? <span className="max-w-48 text-xs text-muted-foreground">{reason}</span> : null}
    </div>
  );
}
