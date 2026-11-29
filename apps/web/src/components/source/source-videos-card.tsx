import { FileVideoIcon } from "lucide-react";
import type { SourceVideo } from "@cliprush/shared-types";
import { StartJobButton } from "@/components/jobs/start-job-button";
import { StatusBadge } from "@/components/status-badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatBytes, formatTimestamp } from "@/lib/format";
import type { Tone } from "@/lib/labels";
import { SourceUpload } from "./source-upload";

const STATUS: Record<SourceVideo["status"], { label: string; tone: Tone }> = {
  pending_upload: { label: "Processing", tone: "info" },
  uploaded: { label: "Processing", tone: "info" },
  probing: { label: "Processing", tone: "info" },
  ready: { label: "Ready", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
};

/** Uploaded source videos for a project, plus the upload form. */
export function SourceVideosCard({
  projectId,
  organizationId,
  sources,
  demo,
}: {
  projectId: string;
  organizationId: string;
  sources: SourceVideo[];
  demo: boolean;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <FileVideoIcon className="size-4 text-violet-300" aria-hidden /> Source video
        </CardTitle>
        <CardDescription>
          Upload a recording you are authorised to use. Shorts, captions and highlights are made from this file, never
          from YouTube.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {sources.length > 0 ? (
          <ul className="divide-y divide-border">
            {sources.map((s) => {
              const meta = STATUS[s.status];
              return (
                <li key={s.id} className="flex items-start justify-between gap-3 py-3 first:pt-0">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{s.originalFilename ?? "Untitled upload"}</p>
                    <p className="text-xs text-muted-foreground tabular-nums">
                      {formatBytes(s.sizeBytes)}
                      {s.durationSeconds ? ` · ${formatTimestamp(s.durationSeconds)}` : ""}
                      {s.width && s.height ? ` · ${s.width}×${s.height}` : ""}
                      {s.fps ? ` · ${Math.round(s.fps)} fps` : ""}
                    </p>
                    {s.errorMessage ? <p className="mt-1 text-xs text-destructive">{s.errorMessage}</p> : null}
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <StatusBadge label={meta.label} tone={meta.tone} />
                    {s.status === "failed" ? (
                      <StartJobButton
                        projectId={projectId}
                        type="media_extract"
                        targetId={s.id}
                        label="Retry"
                        icon={null}
                        variant="outline"
                      />
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        ) : null}

        {demo ? (
          <p className="text-sm text-muted-foreground">Uploads aren&apos;t available in demo mode.</p>
        ) : (
          <SourceUpload projectId={projectId} organizationId={organizationId} />
        )}
      </CardContent>
    </Card>
  );
}
