"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2Icon, PauseIcon, PlayIcon, UploadIcon } from "lucide-react";
import { toast } from "sonner";
import { SOURCE_MIME_TYPES, type RegisterSourceRequest } from "@cliprush/api-contracts";
import { RIGHTS_BASES, type RightsBasis } from "@cliprush/shared-types";
import { registerSourceVideo } from "@/app/(app)/projects/[projectId]/actions";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { formatBytes } from "@/lib/format";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";
import {
  findResumable,
  formatEta,
  SpeedMeter,
  startResumableUpload,
  uploadErrorMessage,
  type ResumableUpload,
} from "@/lib/upload/resumable";

export const RIGHTS_LABELS: Record<RightsBasis, string> = {
  own_content: "It's my own content",
  licensed: "I have a licence to use it",
  written_permission: "I have the owner's written permission",
};

const EXTENSION_TYPES: Record<string, (typeof SOURCE_MIME_TYPES)[number]> = {
  mp4: "video/mp4",
  m4v: "video/mp4",
  mov: "video/quicktime",
  mkv: "video/x-matroska",
  webm: "video/webm",
};

function detectMime(file: File): (typeof SOURCE_MIME_TYPES)[number] | null {
  const byType = SOURCE_MIME_TYPES.find((t) => t === file.type);
  if (byType) return byType;
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  return EXTENSION_TYPES[ext] ?? null;
}

const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "";
const API_KEY = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? "";

type Phase = "idle" | "uploading" | "paused" | "saving";

/**
 * Uploads a video file straight from the browser to private Supabase Storage, then registers it.
 * Uploads are resumable: the file goes up in 6 MB pieces, a dropped connection is retried and
 * continues where it stopped, and choosing the same file again after closing the tab continues
 * the earlier upload. The user must confirm they have the rights to the video: ClipRush never
 * downloads video from YouTube.
 */
export function SourceUpload({ projectId, organizationId }: { projectId: string; organizationId: string }) {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [rights, setRights] = useState<RightsBasis>("own_content");
  const [confirmed, setConfirmed] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [sent, setSent] = useState(0);
  const [speed, setSpeed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [resumeHint, setResumeHint] = useState(false);
  const uploadRef = useRef<ResumableUpload | null>(null);
  const meterRef = useRef(new SpeedMeter());
  const busy = phase !== "idle";
  const prefix = `${organizationId}/${projectId}/`;

  // Leaving the page mid-upload loses nothing (it can be resumed), but warn anyway.
  useEffect(() => {
    if (phase !== "uploading") return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [phase]);

  const choose = async (next: File | null) => {
    setFile(next);
    setError(null);
    setResumeHint(Boolean(next && (await findResumable(next, SUPABASE_URL, prefix).catch(() => null))));
  };

  const accessToken = async () => {
    const supabase = createSupabaseBrowserClient();
    const { data } = (await supabase?.auth.getSession()) ?? { data: { session: null } };
    return data.session?.access_token ?? null;
  };

  /** Starts a new upload, or continues an unfinished one of the same file. */
  const upload = async () => {
    if (!file) return;
    setError(null);
    const mimeType = detectMime(file);
    if (!mimeType) {
      setError("Use an MP4, MOV, MKV or WebM video.");
      return;
    }
    if (!(await accessToken())) {
      setError("Please sign in again.");
      return;
    }

    const ext = file.name.split(".").pop()?.toLowerCase().replace(/[^a-z0-9]/g, "") || "mp4";
    meterRef.current.reset();
    setSpeed(0);
    setPhase("uploading");
    let started: ResumableUpload;
    try {
      started = await startResumableUpload({
        file,
        supabaseUrl: SUPABASE_URL,
        apiKey: API_KEY,
        bucket: "source-videos",
        objectName: `${prefix}${crypto.randomUUID()}.${ext}`,
        resumePrefix: prefix,
        contentType: mimeType,
        getAccessToken: accessToken,
        onProgress: (bytes) => {
          setSent(bytes);
          setSpeed(meterRef.current.add(bytes));
        },
      });
    } catch (err) {
      setPhase("idle");
      setError(err instanceof Error ? err.message : "Could not start the upload.");
      return;
    }
    uploadRef.current = started;
    if (started.resumed) toast.info("Continuing your earlier upload of this file.");

    try {
      await started.done;
    } catch (err) {
      if (uploadRef.current !== started) return; // replaced by a newer attempt
      setPhase("paused");
      setSpeed(0);
      setError(uploadErrorMessage(err as Error));
      return;
    }

    setPhase("saving");
    const request: RegisterSourceRequest = {
      projectId,
      storagePath: started.objectName,
      originalFilename: file.name.slice(0, 255),
      mimeType,
      sizeBytes: file.size,
      rightsBasis: rights,
      rightsConfirmed: true,
    };
    const result = await registerSourceVideo(request);
    uploadRef.current = null;
    setPhase("idle");
    if (!result.ok) {
      setError(result.error);
      return;
    }
    toast.success("Uploaded. Processing the video…");
    setFile(null);
    setSent(0);
    setConfirmed(false);
    setResumeHint(false);
    if (inputRef.current) inputRef.current.value = "";
    router.refresh();
  };

  const pause = async () => {
    const current = uploadRef.current;
    uploadRef.current = null; // the aborted attempt's promise never settles; ignore it
    await current?.pause();
    setPhase("paused");
    setSpeed(0);
  };

  /** Continues from the last piece the server confirmed (tus asks the server for its offset). */
  const resume = () => void upload();

  const percent = file && file.size > 0 ? Math.min(100, Math.round((sent / file.size) * 100)) : 0;

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <Label htmlFor="source-file">Video file</Label>
        <input
          id="source-file"
          ref={inputRef}
          type="file"
          accept="video/mp4,video/quicktime,video/x-matroska,video/webm,.mp4,.mov,.mkv,.webm"
          disabled={busy}
          onChange={(e) => void choose(e.target.files?.[0] ?? null)}
          className="block w-full text-sm text-muted-foreground file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-secondary file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-secondary-foreground"
        />
        {file ? (
          <p className="text-xs text-muted-foreground">
            {file.name} · {formatBytes(file.size)}
          </p>
        ) : null}
        {resumeHint && phase === "idle" ? (
          <p className="text-xs text-primary">You started uploading this file before. It will continue where it stopped.</p>
        ) : null}
      </div>

      <div className="space-y-2">
        <Label htmlFor="rights">Your right to use this video</Label>
        <Select value={rights} onValueChange={(v) => setRights(v as RightsBasis)} disabled={busy}>
          <SelectTrigger id="rights" className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {RIGHTS_BASES.map((b) => (
              <SelectItem key={b} value={b}>
                {RIGHTS_LABELS[b]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <label className="flex items-start gap-2 text-sm text-muted-foreground">
        <input
          type="checkbox"
          checked={confirmed}
          disabled={busy}
          onChange={(e) => setConfirmed(e.target.checked)}
          className="mt-0.5 size-4 accent-[var(--primary)]"
        />
        <span>
          I confirm I own this video or am allowed to edit and publish clips from it. I did not download it from YouTube
          without permission.
        </span>
      </label>

      {busy ? (
        <div className="space-y-1">
          <Progress value={percent} className="h-1.5" aria-label="Upload progress" />
          <p className="text-xs tabular-nums text-muted-foreground" data-testid="upload-status">
            {phase === "saving"
              ? "Saving…"
              : phase === "paused"
                ? `Paused at ${percent}% · ${formatBytes(sent)} of ${formatBytes(file?.size ?? 0)}`
                : `Uploading… ${percent}% · ${formatBytes(sent)} of ${formatBytes(file?.size ?? 0)}` +
                  (speed > 0 ? ` · ${formatBytes(speed)}/s · ${formatEta((file?.size ?? 0) - sent, speed)}` : "")}
          </p>
        </div>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}

      <div className="flex flex-wrap gap-2">
        {phase === "idle" ? (
          <Button type="button" onClick={() => void upload()} disabled={!file || !confirmed}>
            <UploadIcon data-icon="inline-start" />
            {resumeHint ? "Continue upload" : "Upload video"}
          </Button>
        ) : null}
        {phase === "uploading" ? (
          <Button type="button" variant="secondary" onClick={() => void pause()}>
            <PauseIcon data-icon="inline-start" /> Pause
          </Button>
        ) : null}
        {phase === "paused" ? (
          <Button type="button" onClick={resume}>
            <PlayIcon data-icon="inline-start" /> Resume
          </Button>
        ) : null}
        {phase === "saving" ? (
          <Button type="button" disabled>
            <Loader2Icon className="animate-spin" data-icon="inline-start" /> Saving
          </Button>
        ) : null}
      </div>
      <p className="text-xs text-muted-foreground">
        Large files are fine: the upload goes in small pieces and continues where it stopped if your connection drops,
        or if you close the tab and choose the same file again.
      </p>
    </div>
  );
}
