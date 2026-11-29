import { CircleAlertIcon, CircleCheckIcon, YoutubeIcon } from "lucide-react";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { listYouTubeConnections } from "@/lib/data/pipeline";
import { formatDateTime } from "@/lib/format";
import { youtubeConnectConfigured } from "@/lib/health";
import { DisconnectButton } from "./disconnect-button";

const OUTCOME: Record<string, { tone: "success" | "error"; text: string }> = {
  connected: { tone: "success", text: "Channel connected." },
  denied: { tone: "error", text: "Connection cancelled. Google permission was not granted." },
  not_configured: { tone: "error", text: "Google OAuth is not configured yet. See docs/DEVELOPMENT.md." },
  error: { tone: "error", text: "Could not connect the channel." },
};

/** Reads the session and the ?youtube= outcome, so render inside <Suspense>. */
export async function YouTubeConnections({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [{ source, data: connections }, params] = await Promise.all([listYouTubeConnections(), searchParams]);
  const outcome = typeof params.youtube === "string" ? OUTCOME[params.youtube] : undefined;
  const message = typeof params.message === "string" ? params.message : undefined;
  const configured = youtubeConnectConfigured();
  const active = connections.filter((c) => c.status === "active");

  return (
    <div className="space-y-4">
      {outcome ? (
        <p
          role="status"
          className={`flex items-start gap-2 rounded-md px-3 py-2 text-sm ${
            outcome.tone === "success" ? "bg-success/10 text-success" : "bg-destructive/10 text-destructive"
          }`}
        >
          {outcome.tone === "success" ? (
            <CircleCheckIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
          ) : (
            <CircleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
          )}
          {/* `message` comes from our own redirect; React escapes it. */}
          {message ?? outcome.text}
        </p>
      ) : null}

      {connections.length > 0 ? (
        <ul className="divide-y divide-border">
          {connections.map((c) => (
            <li key={c.id} className="flex items-center justify-between gap-4 py-3 first:pt-0">
              <div className="min-w-0">
                <p className="flex items-center gap-2 truncate text-sm font-medium">
                  <YoutubeIcon className="size-4 shrink-0 text-violet-300" aria-hidden />
                  {c.channelTitle ?? c.channelId}
                </p>
                <p className="text-xs text-muted-foreground">
                  {c.lastSyncedAt ? `Last synced ${formatDateTime(c.lastSyncedAt)}` : "Not synced yet"}
                  {c.lastError ? ` · ${c.lastError}` : ""}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <StatusBadge
                  label={c.status === "active" ? "Connected" : c.status === "revoked" ? "Disconnected" : "Error"}
                  tone={c.status === "active" ? "success" : c.status === "revoked" ? "neutral" : "danger"}
                />
                {c.status === "active" ? (
                  <DisconnectButton connectionId={c.id} channelTitle={c.channelTitle ?? c.channelId} />
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">
          {source === "mock" ? "Channels can't be connected in demo mode." : "No channel connected yet."}
        </p>
      )}

      {configured ? (
        <Button asChild variant={active.length > 0 ? "outline" : "default"}>
          {/* A plain link: the route handler sets the state cookie and redirects to Google. */}
          <a href="/api/youtube/connect">{active.length > 0 ? "Connect another channel" : "Connect YouTube channel"}</a>
        </Button>
      ) : (
        <Button disabled>Connect YouTube channel</Button>
      )}
      <p className="text-xs text-muted-foreground">
        Read-only access (youtube.readonly, yt-analytics.readonly). Refresh tokens are encrypted and stored only on the
        worker side. Disconnecting revokes access at Google.
        {!configured ? " Requires Supabase, the worker and GOOGLE_OAUTH_CLIENT_ID." : ""}
      </p>
    </div>
  );
}
