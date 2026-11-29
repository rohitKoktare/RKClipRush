import type { Metadata } from "next";
import { FileVideoIcon, ShieldCheckIcon } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { getSupabaseConfig } from "@/lib/env";
import { ImportVideoForm } from "./import-video-form";

export const metadata: Metadata = { title: "Import Video" };

export default function ImportPage() {
  const persistenceEnabled = getSupabaseConfig() !== null;

  return (
    <>
      <PageHeader
        title="Import video"
        description="Start a project from a YouTube link. The link gives us metadata and, for your own channel, audience-retention analytics."
      />

      <div className="grid gap-6 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader>
            <CardTitle>1 · Link the livestream</CardTitle>
            <CardDescription>We validate the link locally and show YouTube&apos;s official embed.</CardDescription>
          </CardHeader>
          <CardContent>
            <ImportVideoForm persistenceEnabled={persistenceEnabled} />
          </CardContent>
        </Card>

        <div className="space-y-6 xl:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <FileVideoIcon className="size-4 text-violet-300" aria-hidden />
                2 · Upload the authorised source
              </CardTitle>
              <CardDescription>Arrives in a later milestone.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-sm text-muted-foreground">
              <p>
                AI highlight detection runs on a video file you upload, such as your own recording or a file you are
                licensed to use. After creating the project you will upload it from the project page and confirm your
                rights to it.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <ShieldCheckIcon className="size-4 text-violet-300" aria-hidden />
                How we use YouTube
              </CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="list-disc space-y-2 pl-4 text-sm text-muted-foreground">
                <li>Metadata comes from the official YouTube Data API v3.</li>
                <li>Retention analytics need you to connect your own channel through Google OAuth.</li>
                <li>We never download or rip video from YouTube. A public link is not permission to do so.</li>
                <li>
                  Replay timestamps for other creators&apos; videos are not available through official APIs, so that
                  signal is marked unavailable instead of guessed.
                </li>
              </ul>
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}
