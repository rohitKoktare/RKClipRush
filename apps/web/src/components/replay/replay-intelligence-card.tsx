import { ExternalLinkIcon } from "lucide-react";
import { youtubeWatchUrl } from "@cliprush/api-contracts";
import type { RetentionAnalysis } from "@cliprush/shared-types";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatDateTime, formatTimestamp } from "@/lib/format";
import { RetentionChart } from "./retention-chart";

/**
 * Replay Intelligence (Module B): the retention curve from YouTube Analytics and
 * the segments viewers rewatched. Own-channel videos only.
 */
export function ReplayIntelligenceCard({
  retention,
  isOwnChannel,
  videoId,
  linkToYouTube,
  actions,
}: {
  retention: RetentionAnalysis | null;
  isOwnChannel: boolean;
  videoId: string | null;
  /** False for sample data, whose video IDs are fake. */
  linkToYouTube: boolean;
  actions?: React.ReactNode;
}) {
  const spikes = retention ? [...retention.spikes].sort((a, b) => b.intensity - a.intensity) : [];

  return (
    <Card>
      <CardHeader>
        <CardTitle>Replay intelligence</CardTitle>
        <CardDescription>
          Audience watch ratio across the video. Values above 1.00 mean viewers rewound and rewatched.
          {retention?.fetchedAt ? ` Updated ${formatDateTime(retention.fetchedAt)}.` : ""}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {!isOwnChannel ? (
          <p className="text-sm text-muted-foreground">
            Retention is only available for videos on a channel you have connected in Settings. YouTube does not expose
            replay data for other creators&apos; videos, so this signal is excluded from scoring.
          </p>
        ) : !retention ? (
          <p className="text-sm text-muted-foreground">
            No retention data yet. Fetch it below. YouTube Analytics usually lags 24 to 48 hours after publishing.
          </p>
        ) : (
          <>
            <RetentionChart
              samples={retention.samples}
              spikes={retention.spikes}
              durationSeconds={retention.durationSeconds}
            />
            {spikes.length > 0 ? (
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Rewatched segment</TableHead>
                    <TableHead className="text-right">Peak watch ratio</TableHead>
                    <TableHead className="text-right">Intensity</TableHead>
                    {linkToYouTube && videoId ? <TableHead className="sr-only">Open</TableHead> : null}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {spikes.map((s) => (
                    <TableRow key={s.startSeconds}>
                      <TableCell className="tabular-nums">
                        {formatTimestamp(s.startSeconds)}–{formatTimestamp(s.endSeconds)}
                        <span className="text-muted-foreground"> · peak {formatTimestamp(s.peakSeconds)}</span>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{s.peakWatchRatio.toFixed(2)}</TableCell>
                      <TableCell className="text-right tabular-nums">{Math.round(s.intensity * 100)}</TableCell>
                      {linkToYouTube && videoId ? (
                        <TableCell className="text-right">
                          <a
                            href={`${youtubeWatchUrl(videoId)}&t=${Math.floor(s.startSeconds)}s`}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-xs text-violet-300 hover:underline"
                          >
                            Watch <ExternalLinkIcon className="size-3" aria-hidden />
                          </a>
                        </TableCell>
                      ) : null}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <p className="text-sm text-muted-foreground">
                No segment stands out from the normal drop-off, so replay intensity is low across this video.
              </p>
            )}
          </>
        )}
        {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
      </CardContent>
    </Card>
  );
}
