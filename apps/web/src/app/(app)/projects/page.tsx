import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { PlusIcon } from "lucide-react";
import { MockDataBanner } from "@/components/mock-data-banner";
import { PageHeader } from "@/components/page-header";
import { ProjectsTable } from "@/components/projects/projects-table";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { listProjects } from "@/lib/data/projects";

export const metadata: Metadata = { title: "Projects" };

export default function ProjectsPage() {
  return (
    <>
      <PageHeader
        title="Projects"
        description="Each project is one livestream: its YouTube metadata, authorised source file, highlights and clips."
        actions={
          <Button asChild>
            <Link href="/import">
              <PlusIcon data-icon="inline-start" />
              Import video
            </Link>
          </Button>
        }
      />
      <Suspense fallback={<Skeleton className="h-96 rounded-xl" />}>
        <ProjectsContent />
      </Suspense>
    </>
  );
}

async function ProjectsContent() {
  const { source, data: projects } = await listProjects();
  return (
    <>
      {source === "mock" ? <MockDataBanner /> : null}
      <Card>
        <CardContent>
          {projects.length > 0 ? (
            <ProjectsTable projects={projects} />
          ) : (
            <p className="py-12 text-center text-sm text-muted-foreground">
              No projects yet.{" "}
              <Link href="/import" className="text-violet-300 hover:underline">
                Import a video
              </Link>{" "}
              to get started.
            </p>
          )}
        </CardContent>
      </Card>
    </>
  );
}
