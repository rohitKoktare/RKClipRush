import { ExternalLinkIcon, InfoIcon } from "lucide-react";
import { youtubeWatchUrl } from "@cliprush/api-contracts";
import type { HighlightCandidate } from "@cliprush/shared-types";
import { CreateShortButton } from "@/components/jobs/create-short-button";
import { Card, CardContent } from "@/components/ui/card";
import { formatScore, formatTimestamp } from "@/lib/format";
import { CATEGORY_LABELS } from "@/lib/labels";

const SIGNAL_LABELS: Record<string, string> = {
  mentions: "Comments naming it",
  engagement: "Likes & replies",
  independence: "Different viewers",
  chapters: "Chapter context",
  keywords: "Excited wording",
};

/**
 * Moments found from public comments and chapters (Public Video Discovery).
 * Scores measure audience interest, not proof the moment is exciting to watch,
 * so every card is labelled as unverified.
 */
export function DiscoveryList({
  candidates,
  videoId,
  linkToYouTube,
  shorts,
}: {
  candidates: HighlightCandidate[];
  videoId: string | null;
  /** False for sample data, whose video IDs are fake. */
  linkToYouTube: boolean;
  /** Where "Create short" sends the moment: the project's ready source video. */
  shorts: { projectId: string; sourceVideoId: string | null; disabledReason?: string; uploadHref?: string };
}) {
  const ranked = [...candidates].sort((a, b) => (b.finalScore ?? -1) - (a.finalScore ?? -1));

  return (
    <div className="space-y-4">
      <p className="flex items-start gap-2 rounded-md bg-muted/50 p-3 text-xs text-muted-foreground">
        <InfoIcon className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        Ranked by how many different viewers mention each moment in public comments and chapters. This shows audience
        interest, not proof of what happens on screen. Categories are guessed from comment wording. Clipping needs a video
        file you are authorised to use.
      </p>
      <ol className="space-y-4">
        {ranked.map((c, index) => {
          const d = c.discovery;
          if (!d) return null;
          const entries = Object.entries(d.breakdown);
          return (
            <li key={c.id}>
              <Card>
                <CardContent className="grid gap-6 lg:grid-cols-[auto_1fr_20rem]">
                  <div className="flex items-start gap-4">
                    <span className="flex size-8 items-center justify-center rounded-full bg-muted text-sm font-semibold tabular-nums">
                      {index + 1}
                    </span>
                    <div className="text-center">
                      <p className="text-3xl font-semibold tracking-tight tabular-nums text-violet-200">
                        {formatScore(c.finalScore ?? null)}
                      </p>
                      <p className="text-[11px] text-muted-foreground">interest score</p>
                    </div>
                  </div>

                  <div className="min-w-0 space-y-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-md bg-primary/10 px-2 py-0.5 text-xs font-medium text-violet-300">
                        {CATEGORY_LABELS[c.category]} · guess
                      </span>
                      <span className="rounded-md bg-warning/10 px-2 py-0.5 text-xs font-medium text-warning">
                        Unverified
                      </span>
                      <span className="text-xs text-muted-foreground tabular-nums">
                        {formatTimestamp(c.startSeconds)}–{formatTimestamp(c.endSeconds)} · peak{" "}
                        {formatTimestamp(d.peakSeconds)}
                      </span>
                    </div>
                    <h2 className="font-medium">{c.title}</h2>
                    <p className="text-xs text-muted-foreground tabular-nums">
                      {d.mentions} mention{d.mentions === 1 ? "" : "s"} from {d.distinctAuthors} viewers · {d.engagement}{" "}
                      likes and replies
                      {d.chapter ? ` · chapter “${d.chapter}”` : ""}
                    </p>
                    {c.evidence.length > 0 ? (
                      <ul className="space-y-1">
                        {c.evidence.map((e) => (
                          // Public comment text is untrusted; React escapes it.
                          <li key={e} className="border-l-2 border-border pl-3 text-xs text-muted-foreground">
                            {e}
                          </li>
                        ))}
                      </ul>
                    ) : null}
                    <CreateShortButton
                      projectId={shorts.projectId}
                      sourceVideoId={shorts.sourceVideoId}
                      startSeconds={c.startSeconds}
                      endSeconds={c.endSeconds}
                      candidateId={c.id}
                      title={c.title}
                      disabledReason={shorts.disabledReason}
                      uploadHref={shorts.uploadHref}
                    />
                    {linkToYouTube && videoId ? (
                      <a
                        href={`${youtubeWatchUrl(videoId)}&t=${Math.max(0, Math.floor(d.peakSeconds - 5))}s`}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1.5 text-sm text-violet-300 hover:underline"
                      >
                        Watch at {formatTimestamp(Math.max(0, d.peakSeconds - 5))} on YouTube
                        <ExternalLinkIcon className="size-3.5" aria-hidden />
                      </a>
                    ) : null}
                  </div>

                  <ul className="space-y-2">
                    {entries.map(([key, value]) => (
                      <li key={key} className="grid grid-cols-[9rem_1fr_2.5rem] items-center gap-3 text-xs">
                        <span className="truncate text-muted-foreground">{SIGNAL_LABELS[key] ?? key}</span>
                        {value === null ? (
                          <span className="rounded border border-dashed border-border px-2 py-0.5 text-center text-[11px] text-muted-foreground">
                            no data · excluded
                          </span>
                        ) : (
                          <div
                            className="h-1.5 overflow-hidden rounded-full bg-muted"
                            role="meter"
                            aria-label={SIGNAL_LABELS[key] ?? key}
                            aria-valuemin={0}
                            aria-valuemax={100}
                            aria-valuenow={Math.round(value * 100)}
                          >
                            <div className="h-full rounded-full bg-primary" style={{ width: `${value * 100}%` }} />
                          </div>
                        )}
                        <span className="text-right tabular-nums">{formatScore(value)}</span>
                      </li>
                    ))}
                  </ul>
                </CardContent>
              </Card>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
