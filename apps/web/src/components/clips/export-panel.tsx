"use client";

import { useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { DownloadIcon, FileArchiveIcon, Loader2Icon } from "lucide-react";
import { toast } from "sonner";
import { MAX_EXPORT_CLIPS } from "@cliprush/api-contracts";
import { createExport } from "@/app/(app)/clips/actions";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { ExportSummary } from "@/lib/data/exports";
import { formatBytes, formatDateTime } from "@/lib/format";

export interface ExportableClip {
  id: string;
  title: string;
  targetDuration: number;
}

const STATUS_TEXT: Record<ExportSummary["status"], string> = {
  queued: "Waiting for the worker",
  processing: "Building the ZIP…",
  ready: "Ready",
  failed: "Failed",
  expired: "Expired",
};

/** Choose rendered shorts and download them as one ZIP (MP4s plus SRT captions). */
export function ExportPanel({
  clips,
  exports,
  disabledReason,
}: {
  clips: ExportableClip[];
  exports: ExportSummary[];
  disabledReason?: string;
}) {
  const router = useRouter();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, startTransition] = useTransition();
  const allSelected = clips.length > 0 && selected.size === Math.min(clips.length, MAX_EXPORT_CLIPS);

  const toggle = (id: string) =>
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else if (next.size < MAX_EXPORT_CLIPS) next.add(id);
      return next;
    });

  const start = () =>
    startTransition(async () => {
      // Keep the on-screen order in the ZIP.
      const clipIds = clips.filter((c) => selected.has(c.id)).map((c) => c.id);
      const result = await createExport({ clipIds });
      if (!result.ok) {
        toast.error(result.error);
        return;
      }
      toast.success(result.dispatched ? "Building your ZIP…" : "Queued. The worker starts it when it's back.");
      setSelected(new Set());
      router.refresh();
    });

  return (
    <Card className="mb-8">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <FileArchiveIcon className="size-5 text-primary" aria-hidden /> Download several shorts as a ZIP
        </CardTitle>
        <CardDescription>
          Each short is included as its MP4 plus an .srt caption file. ZIPs are kept for 7 days.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {clips.length === 0 ? (
          <p className="text-sm text-muted-foreground">Render a short first; rendered shorts appear here.</p>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-3">
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() =>
                  setSelected(allSelected ? new Set() : new Set(clips.slice(0, MAX_EXPORT_CLIPS).map((c) => c.id)))
                }
              >
                {allSelected ? "Clear" : "Select all"}
              </Button>
              <Button type="button" size="sm" disabled={busy || selected.size === 0 || Boolean(disabledReason)} onClick={start}>
                {busy ? <Loader2Icon className="animate-spin" data-icon="inline-start" /> : <DownloadIcon data-icon="inline-start" />}
                {selected.size > 0 ? `Make ZIP of ${selected.size} short${selected.size === 1 ? "" : "s"}` : "Make ZIP"}
              </Button>
              {disabledReason ? <span className="text-xs text-muted-foreground">{disabledReason}</span> : null}
            </div>
            <ul className="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">
              {clips.map((clip) => (
                <li key={clip.id}>
                  <label className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-sm hover:bg-muted/50">
                    <input
                      type="checkbox"
                      checked={selected.has(clip.id)}
                      onChange={() => toggle(clip.id)}
                      className="size-4 accent-[var(--primary)]"
                      aria-label={`Include ${clip.title}`}
                    />
                    <span className="truncate">{clip.title}</span>
                    <span className="ml-auto shrink-0 text-xs text-muted-foreground tabular-nums">{clip.targetDuration}s</span>
                  </label>
                </li>
              ))}
            </ul>
          </>
        )}
        {exports.length > 0 ? (
          <div className="space-y-2 border-t border-border pt-4">
            <h3 className="text-sm font-medium">Recent ZIPs</h3>
            <ul className="space-y-2">
              {exports.map((e) => (
                <li key={e.id} className="flex flex-wrap items-center gap-3 text-sm" data-testid="export-row">
                  <span className="tabular-nums text-muted-foreground">{formatDateTime(e.createdAt)}</span>
                  <span>
                    {e.clipCount} short{e.clipCount === 1 ? "" : "s"}
                    {e.sizeBytes ? ` · ${formatBytes(e.sizeBytes)}` : ""}
                  </span>
                  <span className={e.status === "failed" ? "text-destructive" : "text-muted-foreground"} data-testid="export-status">
                    {e.status === "failed" ? (e.errorMessage ?? STATUS_TEXT.failed) : STATUS_TEXT[e.status]}
                  </span>
                  {e.downloadUrl ? (
                    <Button size="sm" variant="secondary" asChild className="ml-auto">
                      <a href={e.downloadUrl} download>
                        <DownloadIcon data-icon="inline-start" /> Download ZIP
                      </a>
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
