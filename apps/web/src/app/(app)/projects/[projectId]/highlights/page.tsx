import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { AudioWaveformIcon, PencilIcon, SearchIcon } from "lucide-react";
import { computeHighlightScore } from "@cliprush/shared-types";
import { AutoRefresh } from "@/components/auto-refresh";
import { CreateShortButton } from "@/components/jobs/create-short-button";
import { DiscoveryList } from "@/components/discovery/discovery-list";
import { StartJobButton } from "@/components/jobs/start-job-button";
import { ReviewButtons } from "@/components/highlights/review-buttons";
import { ScoreBreakdown } from "@/components/highlights/score-breakdown";
import { MockDataBanner } from "@/components/mock-data-banner";
import { PageHeader } from "@/components/page-header";
import { ProjectNav } from "@/components/projects/project-nav";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { listSourceVideos } from "@/lib/data/clips";
import { listClips, listHighlights, listJobs } from "@/lib/data/pipeline";
import { getProject } from "@/lib/data/projects";
import { formatScore, formatTimestamp } from "@/lib/format";
import { CATEGORY_LABELS, REVIEW_STATUS_META } from "@/lib/labels";

export const metadata: Metadata = { title: "Highlight results" };

export default function HighlightsPage({ params }: PageProps<"/projects/[projectId]/highlights">) {
  return (
    <Suspense fallback={<Skeleton className="h-[32rem] rounded-xl" />}>
      <Highlights params={params} />
    </Suspense>
  );
}

async function Highlights({ params }: { params: PageProps<"/projects/[projectId]/highlights">["params"] }) {
  const { projectId } = await params;
  const { source, data: project } = await getProject(projectId);
  if (!project) notFound();

  const [{ data: candidates }, { data: clips }, { data: jobs }, { data: sources }] = await Promise.all([
    listHighlights(projectId),
    listClips(projectId),
    listJobs({ projectId }),
    listSourceVideos(projectId),
  ]);
  const readySource = sources.find((s) => s.status === "ready") ?? null;
  const shorts = {
    projectId: project.id,
    sourceVideoId: readySource?.id ?? null,
    disabledReason:
      source === "mock"
        ? "Not available in demo mode."
        : readySource
          ? undefined
          : "You need a video file first.",
    uploadHref: source === "mock" || readySource ? undefined : `/projects/${project.id}`,
  };
  const discoveryRunning = jobs.some(
    (j) => j.type === "public_discovery" && (j.status === "queued" || j.status === "running"),
  );
  const detectJob = jobs.find((j) => j.type === "highlight_detect");
  const detectRunning = detectJob?.status === "queued" || detectJob?.status === "running";

  const discovered = candidates.filter((c) => c.detector === "comment_timestamps");
  const analysed = candidates.filter((c) => c.detector !== "comment_timestamps");
  const isDemo = source === "mock";

  const ranked = analysed
    .map((candidate) => ({ candidate, score: computeHighlightScore(candidate.signals) }))
    // Rejected moments sink to the bottom; otherwise best score first.
    .sort(
      (a, b) =>
        Number(a.candidate.reviewStatus === "rejected") - Number(b.candidate.reviewStatus === "rejected") ||
        (b.score.finalScore ?? -1) - (a.score.finalScore ?? -1),
    );

  return (
    <>
      <PageHeader
        eyebrow={
          <Link href={`/projects/${project.id}`} className="hover:text-foreground">
            {project.title}
          </Link>
        }
        title="Highlight results"
        description="Detected moments ranked by weighted score. Weights are configurable hypotheses; unavailable signals are excluded and the remaining weights are re-normalised."
      />
      {source === "mock" ? (
        <MockDataBanner>
          These highlights are sample data. Configure Supabase and upload a video to find real moments.
        </MockDataBanner>
      ) : null}
      <AutoRefresh active={source !== "mock" && (discoveryRunning || detectRunning)} />
      <ProjectNav projectId={project.id} active="highlights" />

      <section aria-labelledby="discovery-heading" className="mb-10 space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 id="discovery-heading" className="text-lg font-semibold tracking-tight">
              Discovered from public comments
            </h2>
            <p className="text-sm text-muted-foreground">
              Works on any public video. Uses only public comments and chapters from the YouTube Data API.
            </p>
          </div>
          {project.youtubeVideoId ? (
            <StartJobButton
              projectId={project.id}
              type="public_discovery"
              label={discovered.length > 0 ? "Refresh discovery" : "Discover moments"}
              icon={<SearchIcon data-icon="inline-start" />}
              variant="default"
              disabledReason={isDemo ? "Not available in demo mode." : undefined}
            />
          ) : null}
        </div>
        {discovered.length > 0 ? (
          <DiscoveryList candidates={discovered} videoId={project.youtubeVideoId} linkToYouTube={!isDemo} shorts={shorts} />
        ) : (
          <Card>
            <CardContent className="py-8 text-center text-sm text-muted-foreground">
              No discovery results yet. Run discovery to find moments that viewers point at in the comments. Videos need
              a few timestamped comments from different people to produce results.
            </CardContent>
          </Card>
        )}
      </section>

      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Detected from the video file</h2>
          <p className="max-w-3xl text-sm text-muted-foreground">
            Finds sudden loud moments in your uploaded video, then checks how much is moving on screen around them. Scores
            are relative to this video (0.95 means louder or busier than 95% of it). It measures sound and motion, not
            what happens, so review before you post: a menu opening or a streamer shouting can rank high too.
          </p>
        </div>
        <StartJobButton
          projectId={project.id}
          type="highlight_detect"
          targetId={readySource?.id}
          label={ranked.length > 0 ? "Find moments again" : "Find moments in the video"}
          icon={<AudioWaveformIcon data-icon="inline-start" />}
          variant="default"
          disabledReason={
            isDemo ? "Not available in demo mode." : readySource ? undefined : "Upload and process a video file first."
          }
        />
      </div>
      {detectJob && detectJob.status !== "succeeded" ? (
        <p
          className={`mb-4 text-sm ${detectJob.status === "failed" ? "text-destructive" : "text-muted-foreground"}`}
          role={detectJob.status === "failed" ? "alert" : undefined}
        >
          {detectJob.status === "failed"
            ? detectJob.errorMessage ?? "Finding moments failed."
            : `${detectJob.stage ?? "Waiting for the worker"} · ${detectJob.progress}%`}
        </p>
      ) : null}
      {ranked.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center text-sm text-muted-foreground">
            No moments found from the video yet. Click Find moments in the video. It takes about a minute or two, mostly
            spent looking at motion around the loudest moments.
          </CardContent>
        </Card>
      ) : (
        <ol className="space-y-4">
          {ranked.map(({ candidate, score }, index) => {
            const review = REVIEW_STATUS_META[candidate.reviewStatus];
            const clip = clips.find((c) => c.candidateId === candidate.id);
            return (
              <li key={candidate.id}>
                <Card className={candidate.reviewStatus === "rejected" ? "opacity-60" : undefined}>
                  <CardContent className="grid gap-6 lg:grid-cols-[auto_1fr_20rem]">
                    <div className="flex items-start gap-4">
                      <span className="flex size-8 items-center justify-center rounded-full bg-muted text-sm font-semibold tabular-nums">
                        {index + 1}
                      </span>
                      <div className="text-center">
                        <p className="text-3xl font-semibold tracking-tight tabular-nums text-violet-200">
                          {formatScore(score.finalScore)}
                        </p>
                        <p className="text-[11px] text-muted-foreground">
                          {Math.round(score.coverage * 100)}% coverage
                        </p>
                      </div>
                    </div>

                    <div className="min-w-0 space-y-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded-md bg-primary/10 px-2 py-0.5 text-xs font-medium text-violet-300">
                          {CATEGORY_LABELS[candidate.category]}
                        </span>
                        <StatusBadge label={review.label} tone={review.tone} />
                        <span className="text-xs text-muted-foreground tabular-nums">
                          {formatTimestamp(candidate.startSeconds)}–{formatTimestamp(candidate.endSeconds)} ·{" "}
                          {Math.round(candidate.endSeconds - candidate.startSeconds)}s
                          {candidate.detector === "media_signals" ? null : ` · confidence ${Math.round(candidate.confidence * 100)}%`}
                        </span>
                      </div>
                      <h2 className="font-medium">{candidate.title}</h2>
                      <ul className="flex flex-wrap gap-1.5">
                        {candidate.evidence.map((e) => (
                          <li key={e} className="rounded bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                            {e}
                          </li>
                        ))}
                      </ul>
                      <div className="flex flex-wrap gap-2 pt-1">
                        <ReviewButtons
                          candidateId={candidate.id}
                          status={candidate.reviewStatus}
                          disabledReason={isDemo ? "Not available in demo mode." : undefined}
                        />
                        <CreateShortButton
                          projectId={shorts.projectId}
                          sourceVideoId={shorts.sourceVideoId}
                          startSeconds={candidate.startSeconds}
                          endSeconds={candidate.endSeconds}
                          candidateId={candidate.id}
                          title={candidate.title}
                          disabledReason={shorts.disabledReason}
                          uploadHref={shorts.uploadHref}
                        />
                        {clip ? (
                          <Button size="sm" variant="outline" asChild>
                            <Link href={`/projects/${project.id}/clips/${clip.id}`}>
                              <PencilIcon data-icon="inline-start" /> Edit clip
                            </Link>
                          </Button>
                        ) : null}
                      </div>
                    </div>

                    <ScoreBreakdown result={score} />
                  </CardContent>
                </Card>
              </li>
            );
          })}
        </ol>
      )}
    </>
  );
}
