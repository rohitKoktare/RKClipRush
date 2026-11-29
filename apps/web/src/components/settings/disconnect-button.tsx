"use client";

import { useTransition } from "react";
import { useRouter } from "next/navigation";
import { Loader2Icon } from "lucide-react";
import { toast } from "sonner";
import { disconnectYouTubeChannel } from "@/app/(app)/settings/actions";
import { Button } from "@/components/ui/button";

export function DisconnectButton({ connectionId, channelTitle }: { connectionId: string; channelTitle: string }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  return (
    <Button
      variant="ghost"
      size="sm"
      disabled={pending}
      onClick={() => {
        if (!window.confirm(`Disconnect ${channelTitle}? ClipRush will lose access to its analytics.`)) return;
        startTransition(async () => {
          const result = await disconnectYouTubeChannel(connectionId);
          if (result.ok) toast.success("Channel disconnected.");
          else toast.error(result.error);
          router.refresh();
        });
      }}
    >
      {pending ? <Loader2Icon className="animate-spin" data-icon="inline-start" /> : null}
      Disconnect
    </Button>
  );
}
