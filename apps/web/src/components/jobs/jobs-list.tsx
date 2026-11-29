import type { ProcessingJob } from "@cliprush/shared-types";
import { StatusBadge } from "@/components/status-badge";
import { Progress } from "@/components/ui/progress";
import { JOB_STATUS_META, JOB_TYPE_LABELS } from "@/lib/labels";

export function JobsList({
  jobs,
  projectTitles,
}: {
  jobs: ProcessingJob[];
  /** Optional map of projectId -> title to show which project a job belongs to. */
  projectTitles?: Record<string, string>;
}) {
  if (jobs.length === 0) {
    return <p className="py-6 text-center text-sm text-muted-foreground">No processing jobs yet.</p>;
  }

  return (
    <ul className="divide-y divide-border">
      {jobs.map((job) => {
        const status = JOB_STATUS_META[job.status];
        return (
          <li key={job.id} className="space-y-2 py-3 first:pt-0 last:pb-0">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium">{JOB_TYPE_LABELS[job.type]}</p>
                <p className="truncate text-xs text-muted-foreground">
                  {projectTitles?.[job.projectId] ? `${projectTitles[job.projectId]} · ` : ""}
                  Attempt {job.attempts}/{job.maxAttempts}
                  {job.stage ? ` · ${job.stage}` : ""}
                </p>
              </div>
              <StatusBadge label={status.label} tone={status.tone} />
            </div>
            {job.status === "running" || job.status === "queued" ? (
              <div className="flex items-center gap-3">
                <Progress value={job.progress} className="h-1.5" aria-label={`${JOB_TYPE_LABELS[job.type]} progress`} />
                <span className="w-9 text-right text-xs tabular-nums text-muted-foreground">{job.progress}%</span>
              </div>
            ) : null}
            {job.errorMessage ? <p className="text-xs text-destructive">{job.errorMessage}</p> : null}
          </li>
        );
      })}
    </ul>
  );
}
