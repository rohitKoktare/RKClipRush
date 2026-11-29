import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { DownloadIcon } from "lucide-react";
import { CaptionPreview } from "@/components/captions/caption-preview";
import { MockDataBanner } from "@/components/mock-data-banner";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { CAPTION_PRESETS, getCaptionPreset } from "@/lib/captions/presets";
import { signedStorageUrl } from "@/lib/data/clips";
import { listClips } from "@/lib/data/pipeline";
import { formatTimestamp } from "@/lib/format";
import { CLIP_STATUS_META } from "@/lib/labels";

export const metadata: Metadata = { title: "Generated Clips" };

export default function ClipsPage() {
  return (
    <>
      <PageHeader
        title="Generated clips"
        description="Vertical 1080×1920 Shorts created from approved highlights."
        actions={
          <Button disabled title="Batch ZIP export arrives with Module G">
            <DownloadIcon data-icon="inline-start" />
            Export all (ZIP)
          </Button>
        }
      />
      <Suspense fallback={<Skeleton className="h-96 rounded-xl" />}>
        <ClipsGrid />
      </Suspense>
    </>
  );
}

async function ClipsGrid() {
  const { source, data: clips } = await listClips();
  // Rendered shorts show their real thumbnail (short-lived signed URL); the rest show a style preview.
  const thumbnails = await Promise.all(
    clips.map((c) => (c.status === "rendered" ? signedStorageUrl("clip-renders", c.thumbnailPath ?? null) : null)),
  );
  return (
    <>
      {source === "mock" ? <MockDataBanner /> : null}
      {clips.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center text-sm text-muted-foreground">
            No clips yet. Approve highlights on a project to create clips.
          </CardContent>
        </Card>
      ) : (
        <ul className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {clips.map((clip, index) => {
            const status = CLIP_STATUS_META[clip.status];
            const preset = getCaptionPreset(clip.captionPresetKey) ?? CAPTION_PRESETS[0]!;
            return (
              <li key={clip.id}>
                <Card className="gap-3 pt-4">
                  {thumbnails[index] ? (
                    // eslint-disable-next-line @next/next/no-img-element -- signed, short-lived storage URL
                    <img
                      src={thumbnails[index]!}
                      alt={`Thumbnail of ${clip.title}`}
                      className="mx-auto rounded-2xl ring-1 ring-border"
                      style={{ height: 300, width: (300 * 9) / 16, objectFit: "cover" }}
                    />
                  ) : (
                    <CaptionPreview text={clip.title} style={preset.style} heightPx={300} highlightIndex={0} />
                  )}
                  <CardContent className="space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <Link
                        href={`/projects/${clip.projectId}/clips/${clip.id}`}
                        className="truncate font-medium hover:text-violet-300"
                      >
                        {clip.title}
                      </Link>
                      <StatusBadge label={status.label} tone={status.tone} />
                    </div>
                    <p className="text-xs text-muted-foreground tabular-nums">
                      {formatTimestamp(clip.startSeconds)}–{formatTimestamp(clip.endSeconds)} · {clip.targetDuration}s
                      target · {preset.name}
                    </p>
                  </CardContent>
                </Card>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}
