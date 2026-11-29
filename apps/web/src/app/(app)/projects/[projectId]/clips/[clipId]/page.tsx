import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { AutoRefresh } from "@/components/auto-refresh";
import { MockDataBanner } from "@/components/mock-data-banner";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  getClipDetail,
  listAudioTracks,
  listCaptions,
  listCaptionTemplates,
  listClipJobs,
  listSourceVideos,
  signedStorageUrl,
} from "@/lib/data/clips";
import { getProject } from "@/lib/data/projects";
import { CLIP_STATUS_META } from "@/lib/labels";
import { getCapabilities } from "@/lib/worker-client";
import { ClipEditor } from "./clip-editor";

export const metadata: Metadata = { title: "Clip editor" };

export default function ClipEditorPage({ params }: PageProps<"/projects/[projectId]/clips/[clipId]">) {
  return (
    <Suspense fallback={<Skeleton className="h-[36rem] rounded-xl" />}>
      <ClipEditorContent params={params} />
    </Suspense>
  );
}

function fileSlug(title: string): string {
  const slug = title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
  return `${slug || "short"}.mp4`;
}

async function ClipEditorContent({ params }: { params: PageProps<"/projects/[projectId]/clips/[clipId]">["params"] }) {
  const { projectId, clipId } = await params;
  const [{ source, data: project }, { data: clip }] = await Promise.all([getProject(projectId), getClipDetail(clipId)]);
  if (!project || !clip || clip.projectId !== project.id) notFound();

  const isDemo = source === "mock";
  const [{ data: templates }, { data: sources }, captions, jobs, audioTracks, capabilities] = await Promise.all([
    listCaptionTemplates(),
    listSourceVideos(projectId),
    listCaptions(clipId, clip.endSeconds - clip.startSeconds),
    listClipJobs(clipId),
    isDemo ? Promise.resolve([]) : listAudioTracks(project.organizationId),
    getCapabilities(),
  ]);
  const sourceVideo = sources.find((s) => s.id === clip.sourceVideoId) ?? null;
  const rendered = clip.status === "rendered" ? clip.storagePath : null;
  const [sourceUrl, renderUrl, downloadUrl, posterUrl] = await Promise.all([
    signedStorageUrl("source-videos", sourceVideo?.status === "ready" ? sourceVideo.storagePath : null),
    signedStorageUrl("clip-renders", rendered),
    signedStorageUrl("clip-renders", rendered, 3600, fileSlug(clip.title)),
    signedStorageUrl("clip-renders", rendered ? (clip.thumbnailPath ?? null) : null),
  ]);

  const status = CLIP_STATUS_META[clip.status];
  const active = jobs.some((j) => j.status === "queued" || j.status === "running");
  // Reset the editor's local state when a caption job finishes so the new captions appear.
  const captionVersion = jobs.find((j) => j.type === "caption_generate" && j.status === "succeeded")?.id ?? "none";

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
      {isDemo ? (
        <MockDataBanner>
          This is sample data, so there is no video to play and nothing can be saved or rendered. Configure Supabase,
          upload a source video and the editor becomes fully live.
        </MockDataBanner>
      ) : null}
      <AutoRefresh active={!isDemo && active} />
      <ClipEditor
        key={`${clip.id}-${captionVersion}`}
        clip={clip}
        projectId={project.id}
        organizationId={project.organizationId}
        audioTracks={audioTracks}
        scriptWriter={capabilities.scriptWriter}
        templates={templates}
        source={sourceVideo}
        sourceUrl={sourceUrl}
        initialCaptions={captions}
        jobs={jobs}
        renderUrl={renderUrl}
        downloadUrl={downloadUrl}
        posterUrl={posterUrl}
        persistence={!isDemo}
      />
    </>
  );
}
