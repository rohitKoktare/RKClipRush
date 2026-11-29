"use client";

import { useTransition } from "react";
import { useRouter } from "next/navigation";
import { Trash2Icon } from "lucide-react";
import { toast } from "sonner";
import { deleteCaptionTemplate } from "@/app/(app)/caption-templates/actions";
import { Button } from "@/components/ui/button";

export function DeleteTemplateButton({ templateId, name }: { templateId: string; name: string }) {
  const router = useRouter();
  const [busy, startTransition] = useTransition();
  return (
    <Button
      type="button"
      size="sm"
      variant="ghost"
      disabled={busy}
      aria-label={`Delete template ${name}`}
      onClick={() =>
        startTransition(async () => {
          if (!window.confirm(`Delete the template "${name}"? Shorts that used it keep their look.`)) return;
          const result = await deleteCaptionTemplate(templateId);
          if (!result.ok) toast.error(result.error);
          else toast.success("Template deleted.");
          router.refresh();
        })
      }
    >
      <Trash2Icon data-icon="inline-start" /> Delete
    </Button>
  );
}
