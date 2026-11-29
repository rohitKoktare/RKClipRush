import { Suspense } from "react";
import type { Metadata } from "next";
import { connection } from "next/server";
import { YoutubeIcon } from "lucide-react";
import { DEFAULT_SIGNAL_WEIGHTS, SIGNAL_LABELS, SIGNAL_TYPES } from "@cliprush/shared-types";
import type { ComponentHealth } from "@cliprush/api-contracts";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { YouTubeConnections } from "@/components/settings/youtube-connections";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { checkHealth } from "@/lib/health";
import type { Tone } from "@/lib/labels";

export const metadata: Metadata = { title: "Settings" };

const HEALTH_TONE: Record<ComponentHealth["status"], { label: string; tone: Tone }> = {
  ok: { label: "Connected", tone: "success" },
  unconfigured: { label: "Not configured", tone: "warning" },
  down: { label: "Unreachable", tone: "danger" },
};

export default function SettingsPage({ searchParams }: PageProps<"/settings">) {
  return (
    <>
      <PageHeader title="Settings" description="Integrations, YouTube channel and scoring configuration." />
      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Integrations</CardTitle>
            <CardDescription>Live status checked on page load. Secrets are never shown.</CardDescription>
          </CardHeader>
          <CardContent>
            <Suspense fallback={<Skeleton className="h-32" />}>
              <IntegrationStatus />
            </Suspense>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <YoutubeIcon className="size-4 text-violet-300" aria-hidden /> YouTube channel
            </CardTitle>
            <CardDescription>
              Connect your channel with Google OAuth to unlock audience-retention analytics for your own videos.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Suspense fallback={<Skeleton className="h-24" />}>
              <YouTubeConnections searchParams={searchParams} />
            </Suspense>
          </CardContent>
        </Card>

        <Card className="xl:col-span-2">
          <CardHeader>
            <CardTitle>Highlight scoring weights</CardTitle>
            <CardDescription>
              Initial hypotheses, not tuned yet. Signals that are unavailable for a video are excluded and the rest are
              re-normalised.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="grid gap-3 sm:grid-cols-5">
              {SIGNAL_TYPES.map((signal) => (
                <li key={signal} className="rounded-lg border border-border p-4">
                  <p className="text-2xl font-semibold tabular-nums">
                    {Math.round(DEFAULT_SIGNAL_WEIGHTS[signal] * 100)}%
                  </p>
                  <p className="text-xs text-muted-foreground">{SIGNAL_LABELS[signal]}</p>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>
    </>
  );
}

async function IntegrationStatus() {
  await connection();
  const health = await checkHealth();
  const rows: { name: string; health: ComponentHealth }[] = [
    { name: "Supabase (database & auth)", health: health.components.supabase },
    { name: "Processing worker", health: health.components.worker },
    { name: "YouTube Data API", health: health.components.youtubeDataApi },
    { name: "Google OAuth (channel connection)", health: health.components.googleOAuth },
  ];
  return (
    <ul className="divide-y divide-border">
      {rows.map(({ name, health: h }) => (
        <li key={name} className="flex items-center justify-between gap-4 py-3 first:pt-0 last:pb-0">
          <div>
            <p className="text-sm font-medium">{name}</p>
            {h.detail ? <p className="text-xs text-muted-foreground">{h.detail}</p> : null}
          </div>
          <StatusBadge label={HEALTH_TONE[h.status].label} tone={HEALTH_TONE[h.status].tone} />
        </li>
      ))}
    </ul>
  );
}
