import Link from "next/link";
import type { Project } from "@cliprush/shared-types";
import { StatusBadge } from "@/components/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatDateTime, formatTimestamp } from "@/lib/format";
import { PROJECT_STATUS_META } from "@/lib/labels";

export function ProjectsTable({ projects }: { projects: Project[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead>Project</TableHead>
          <TableHead>Status</TableHead>
          <TableHead className="hidden md:table-cell">Length</TableHead>
          <TableHead className="hidden md:table-cell text-right">Highlights</TableHead>
          <TableHead className="hidden md:table-cell text-right">Clips</TableHead>
          <TableHead className="hidden lg:table-cell">Updated</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {projects.map((project) => {
          const status = PROJECT_STATUS_META[project.status];
          return (
            <TableRow key={project.id}>
              <TableCell className="max-w-80">
                <Link href={`/projects/${project.id}`} className="block truncate font-medium hover:text-violet-300">
                  {project.title}
                </Link>
                <p className="truncate text-xs text-muted-foreground">
                  {project.youtube?.channelTitle ?? (project.youtubeVideoId ? "Metadata not fetched yet" : "No YouTube link")}
                  {project.isOwnChannel ? " · your channel" : ""}
                </p>
              </TableCell>
              <TableCell>
                <StatusBadge label={status.label} tone={status.tone} />
              </TableCell>
              <TableCell className="hidden md:table-cell tabular-nums text-muted-foreground">
                {project.youtube ? formatTimestamp(project.youtube.durationSeconds) : "—"}
              </TableCell>
              <TableCell className="hidden md:table-cell text-right tabular-nums">{project.highlightCount}</TableCell>
              <TableCell className="hidden md:table-cell text-right tabular-nums">{project.clipCount}</TableCell>
              <TableCell className="hidden lg:table-cell text-muted-foreground">
                {formatDateTime(project.updatedAt)}
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}
