import { Suspense } from "react";
import Link from "next/link";
import { notFound } from "next/navigation";
import {
  CheckCircle2Icon,
  CircleDashedIcon,
  CircleDotIcon,
  CircleSlashIcon,
  ActivityIcon,
  ExternalLinkIcon,
  LockIcon,
  RefreshCwIcon,
  TriangleAlertIcon,
} from "lucide-react";
import { youtubeWatchUrl } from "@cliprush/api-contracts";
import { AutoRefresh } from "@/components/auto-refresh";
import { JobsList } from "@/components/jobs/jobs-list";
import { StartJobButton } from "@/components/jobs/start-job-button";
import { MockDataBanner } from "@/components/mock-data-banner";
import { PageHeader } from "@/components/page-header";
import { ProjectNav } from "@/components/projects/project-nav";
import { SignalAvailability } from "@/components/projects/signal-availability";
import { ReplayIntelligenceCard } from "@/components/replay/replay-intelligence-card";
import { SourceVideosCard } from "@/components/source/source-videos-card";
import { StatusBadge } from "@/components/status-badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { listSourceVideos } from "@/lib/data/clips";
import { getRetention, listJobs, listSignals } from "@/lib/data/pipeline";
import { getProject } from "@/lib/data/projects";
import { formatDateTime, formatTimestamp } from "@/lib/format";
import { PROJECT_STATUS_META } from "@/lib/labels";
import { getPipelineSteps, type StepState } from "@/lib/pipeline-steps";

export default function ProjectDetailsPage({ params }: PageProps<"/projects/[projectId]">) {
  return (
    <Suspense fallback={<Skeleton className="h-[32rem] rounded-xl" />}>
      <ProjectDetails params={params} />
    </Suspense>
  );
}

const STEP_ICON: Record<StepState, { icon: typeof CheckCircle2Icon; className: string }> = {
  done: { icon: CheckCircle2Icon, className: "text-success" },
  current: { icon: CircleDotIcon, className: "text-violet-300" },
  upcoming: { icon: CircleDashedIcon, className: "text-muted-foreground" },
  blocked: { icon: CircleSlashIcon, className: "text-destructive" },
  limited: { icon: TriangleAlertIcon, className: "text-warning" },
};

async function ProjectDetails({ params }: { params: PageProps<"/projects/[projectId]">["params"] }) {
  const { projectId } = await params;
  const { source, data: project } = await getProject(projectId);
  if (!project) notFound();

  const [{ data: jobs }, { data: signals }, { data: retention }, { data: sources }] = await Promise.all([
    listJobs({ projectId }),
    listSignals(projectId),
    getRetention(projectId, project.youtube?.durationSeconds ?? null),
    listSourceVideos(projectId),
  ]);
  const isDemo = source === "mock";
  const hasActiveJobs = jobs.some((j) => j.status === "queued" || j.status === "running");
  const demoReason = isDemo ? "Not available in demo mode." : undefined;
  const status = PROJECT_STATUS_META[project.status];
  const steps = getPipelineSteps(project);

  return (
    <>
      <PageHeader
        eyebrow={
          <Link href="/projects" className="hover:text-foreground">
            Projects
          </Link>
        }
        title={project.title}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge label={status.label} tone={status.tone} />
            <span>Created {formatDateTime(project.createdAt)}</span>
          </span>
        }
      />
      {isDemo ? <MockDataBanner /> : null}
      <AutoRefresh active={!isDemo && hasActiveJobs} />
      <ProjectNav projectId={project.id} active="overview" />

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle>Pipeline</CardTitle>
              <CardDescription>What has happened to this livestream so far.</CardDescription>
            </CardHeader>
            <CardContent>
              <ol className="space-y-4">
                {steps.map((step) => {
                  const { icon: Icon, className } = STEP_ICON[step.state];
                  return (
                    <li key={step.key} className="flex gap-3">
                      <Icon className={`mt-0.5 size-4 shrink-0 ${className}`} aria-label={step.state} />
                      <div>
                        <p className="text-sm font-medium">{step.title}</p>
                        <p className="text-sm text-muted-foreground">{step.detail}</p>
                      </div>
                    </li>
                  );
                })}
              </ol>
            </CardContent>
          </Card>

          <SourceVideosCard
            projectId={project.id}
            organizationId={project.organizationId}
            sources={sources}
            demo={isDemo}
          />

          <ReplayIntelligenceCard
            retention={retention}
            isOwnChannel={project.isOwnChannel}
            videoId={project.youtubeVideoId}
            linkToYouTube={!isDemo}
            actions={
              project.isOwnChannel ? (
                <StartJobButton
                  projectId={project.id}
                  type="retention_fetch"
                  label={retention ? "Refresh retention" : "Fetch retention"}
                  icon={<ActivityIcon data-icon="inline-start" />}
                  disabledReason={demoReason}
                />
              ) : null
            }
          />

          <Card>
            <CardHeader>
              <CardTitle>Processing jobs</CardTitle>
            </CardHeader>
            <CardContent>
              <JobsList jobs={jobs} />
            </CardContent>
          </Card>
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>YouTube source</CardTitle>
              <CardDescription>
                {project.isOwnChannel ? "Your connected channel" : "Public metadata only"}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {project.youtube ? (
                <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
                  <dt className="text-muted-foreground">Title</dt>
                  <dd className="truncate">{project.youtube.title}</dd>
                  <dt className="text-muted-foreground">Channel</dt>
                  <dd className="truncate">{project.youtube.channelTitle}</dd>
                  <dt className="text-muted-foreground">Length</dt>
                  <dd className="tabular-nums">{formatTimestamp(project.youtube.durationSeconds)}</dd>
                </dl>
              ) : (
                <p className="text-muted-foreground">Metadata has not been fetched yet.</p>
              )}
              {project.youtubeVideoId && source !== "mock" ? (
                <a
                  href={youtubeWatchUrl(project.youtubeVideoId)}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 text-violet-300 hover:underline"
                >
                  Open on YouTube <ExternalLinkIcon className="size-3.5" aria-hidden />
                </a>
              ) : null}
              {project.youtubeVideoId ? (
                <StartJobButton
                  projectId={project.id}
                  type="metadata_fetch"
                  label={project.youtube ? "Refresh metadata" : "Fetch metadata"}
                  icon={<RefreshCwIcon data-icon="inline-start" />}
                  variant="outline"
                  disabledReason={demoReason}
                />
              ) : null}
              <p className="flex items-start gap-2 rounded-md bg-muted/50 p-3 text-xs text-muted-foreground">
                <LockIcon className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                Video content is never downloaded from YouTube. Analysis uses the file you upload.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Scoring signals</CardTitle>
              <CardDescription>Missing signals are excluded, not scored as zero.</CardDescription>
            </CardHeader>
            <CardContent>
              <SignalAvailability signals={signals} />
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}
