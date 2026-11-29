import { Suspense } from "react";
import Link from "next/link";
import { FilmIcon, FolderKanbanIcon, PlusIcon, SparklesIcon, VideoIcon } from "lucide-react";
import { JobsList } from "@/components/jobs/jobs-list";
import { MockDataBanner } from "@/components/mock-data-banner";
import { PageHeader } from "@/components/page-header";
import { ProjectsTable } from "@/components/projects/projects-table";
import { StatCard } from "@/components/stat-card";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { listJobs } from "@/lib/data/pipeline";
import { listProjects } from "@/lib/data/projects";
import { formatCount } from "@/lib/format";

export default function DashboardPage() {
  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Your livestreams, detected highlights and Shorts in one place."
        actions={
          <Button asChild>
            <Link href="/import">
              <PlusIcon data-icon="inline-start" />
              Import video
            </Link>
          </Button>
        }
      />
      <Suspense fallback={<DashboardSkeleton />}>
        <DashboardContent />
      </Suspense>
    </>
  );
}

async function DashboardContent() {
  const [{ source, data: projects }, { data: jobs }] = await Promise.all([
    listProjects(),
    listJobs({ activeOnly: true }),
  ]);
  const videosProcessed = projects.filter((p) => p.highlightCount > 0).length;
  const highlights = projects.reduce((sum, p) => sum + p.highlightCount, 0);
  const clips = projects.reduce((sum, p) => sum + p.clipCount, 0);
  const projectTitles = Object.fromEntries(projects.map((p) => [p.id, p.title]));

  return (
    <>
      {source === "mock" ? <MockDataBanner /> : null}

      <section aria-label="Totals" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Total projects" value={formatCount(projects.length)} icon={FolderKanbanIcon} />
        <StatCard label="Videos processed" value={formatCount(videosProcessed)} icon={VideoIcon} />
        <StatCard label="Highlights detected" value={formatCount(highlights)} icon={SparklesIcon} />
        <StatCard label="Clips generated" value={formatCount(clips)} icon={FilmIcon} />
      </section>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader>
            <CardTitle>Recent projects</CardTitle>
            <CardDescription>Latest imports and their pipeline status.</CardDescription>
            <CardAction>
              <Button asChild variant="ghost" size="sm">
                <Link href="/projects">View all</Link>
              </Button>
            </CardAction>
          </CardHeader>
          <CardContent>
            {projects.length > 0 ? (
              <ProjectsTable projects={projects.slice(0, 5)} />
            ) : (
              <p className="py-8 text-center text-sm text-muted-foreground">
                No projects yet.{" "}
                <Link href="/import" className="text-violet-300 hover:underline">
                  Import your first livestream
                </Link>
                .
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Processing jobs</CardTitle>
            <CardDescription>Background work on the worker.</CardDescription>
          </CardHeader>
          <CardContent>
            <JobsList jobs={jobs} projectTitles={projectTitles} />
          </CardContent>
        </Card>
      </div>
    </>
  );
}

function DashboardSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading dashboard">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="h-28 rounded-xl" />
        ))}
      </div>
      <div className="grid gap-6 xl:grid-cols-3">
        <Skeleton className="h-80 rounded-xl xl:col-span-2" />
        <Skeleton className="h-80 rounded-xl" />
      </div>
    </div>
  );
}
