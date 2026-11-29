"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2Icon, UploadIcon } from "lucide-react";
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

/**
 * Uploads a video file straight from the browser to private Supabase Storage (with a
 * progress bar), then registers it. The user must confirm they have the rights to the
 * video: ClipRush never downloads video from YouTube.
 */
export function SourceUpload({ projectId, organizationId }: { projectId: string; organizationId: string }) {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [rights, setRights] = useState<RightsBasis>("own_content");
  const [confirmed, setConfirmed] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = progress !== null;

  const upload = async () => {
    if (!file) return;
    setError(null);
    const mimeType = detectMime(file);
    if (!mimeType) {
      setError("Use an MP4, MOV, MKV or WebM video.");
      return;
    }
    const supabase = createSupabaseBrowserClient();
    const { data } = (await supabase?.auth.getSession()) ?? { data: { session: null } };
    const token = data.session?.access_token;
    if (!supabase || !token) {
      setError("Please sign in again.");
      return;
    }

    const ext = file.name.split(".").pop()?.toLowerCase().replace(/[^a-z0-9]/g, "") || "mp4";
    const storagePath = `${organizationId}/${projectId}/${crypto.randomUUID()}.${ext}`;
    setProgress(0);

    // XMLHttpRequest, because fetch cannot report upload progress.
    const uploaded = await new Promise<{ ok: true } | { ok: false; error: string }>((resolve) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${process.env.NEXT_PUBLIC_SUPABASE_URL}/storage/v1/object/source-videos/${storagePath}`);
      xhr.setRequestHeader("apikey", process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? "");
      xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      xhr.setRequestHeader("Content-Type", mimeType);
      xhr.upload.onprogress = (e) => e.lengthComputable && setProgress(Math.round((e.loaded / e.total) * 100));
      xhr.onerror = () => resolve({ ok: false, error: "The upload was interrupted. Check your connection and try again." });
      xhr.onload = () =>
        xhr.status >= 200 && xhr.status < 300
          ? resolve({ ok: true })
          : resolve({
              ok: false,
              error: xhr.status === 413 ? "That file is larger than the storage limit." : `Upload failed (${xhr.status}).`,
            });
      xhr.send(file);
    });
    if (!uploaded.ok) {
      setProgress(null);
      setError(uploaded.error);
      return;
    }

    const request: RegisterSourceRequest = {
      projectId,
      storagePath,
      originalFilename: file.name.slice(0, 255),
      mimeType,
      sizeBytes: file.size,
      rightsBasis: rights,
      rightsConfirmed: true,
    };
    const result = await registerSourceVideo(request);
    setProgress(null);
    if (!result.ok) {
      setError(result.error);
      return;
    }
    toast.success("Uploaded. Processing the video…");
    setFile(null);
    setConfirmed(false);
    if (inputRef.current) inputRef.current.value = "";
    router.refresh();
  };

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
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          className="block w-full text-sm text-muted-foreground file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-secondary file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-secondary-foreground"
        />
        {file ? (
          <p className="text-xs text-muted-foreground">
            {file.name} · {formatBytes(file.size)}
          </p>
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
          <Progress value={progress} className="h-1.5" aria-label="Upload progress" />
          <p className="text-xs text-muted-foreground tabular-nums">Uploading… {progress}%</p>
        </div>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}

      <Button type="button" onClick={upload} disabled={!file || !confirmed || busy}>
        {busy ? <Loader2Icon className="animate-spin" data-icon="inline-start" /> : <UploadIcon data-icon="inline-start" />}
        Upload video
      </Button>
    </div>
  );
}
