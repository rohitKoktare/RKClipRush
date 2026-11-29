import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { MockDataBanner } from "@/components/mock-data-banner";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Skeleton } from "@/components/ui/skeleton";
import { getClip } from "@/lib/data/pipeline";
import { getProject } from "@/lib/data/projects";
import { CLIP_STATUS_META } from "@/lib/labels";
import { MOCK_CAPTION_TEXT } from "@/lib/mock/data";
import { ClipEditor } from "./clip-editor";

export const metadata: Metadata = { title: "Clip editor" };

export default function ClipEditorPage({ params }: PageProps<"/projects/[projectId]/clips/[clipId]">) {
  return (
    <Suspense fallback={<Skeleton className="h-[36rem] rounded-xl" />}>
      <ClipEditorContent params={params} />
    </Suspense>
  );
}

async function ClipEditorContent({ params }: { params: PageProps<"/projects/[projectId]/clips/[clipId]">["params"] }) {
  const { projectId, clipId } = await params;
  const [{ source, data: project }, { data: clip }] = await Promise.all([getProject(projectId), getClip(clipId)]);
  if (!project || !clip || clip.projectId !== project.id) notFound();

  const status = CLIP_STATUS_META[clip.status];
  return (
    <>
      <PageHeader
        eyebrow={
          <Link href={`/projects/${project.id}/highlights`} className="hover:text-foreground">
            {project.title} · Highlights
          </Link>
        }
        title={clip.title}
        description={<StatusBadge label={status.label} tone={status.tone} />}
      />
      {source === "mock" ? <MockDataBanner /> : null}
      <ClipEditor
        clip={clip}
        sourceDuration={project.youtube?.durationSeconds ?? null}
        // Placeholder until captions come from transcription (Module F).
        sampleCaption={MOCK_CAPTION_TEXT}
      />
    </>
  );
}
