"use client";

import { useRef, useState } from "react";
import { Loader2Icon, UploadIcon } from "lucide-react";
import { MAX_AUDIO_BYTES, type RegisterAudioTrackRequest } from "@cliprush/api-contracts";
import { RIGHTS_BASES, type RightsBasis } from "@cliprush/shared-types";
import { registerAudioTrack } from "@/app/(app)/projects/[projectId]/actions";
import { RIGHTS_LABELS } from "@/components/source/source-upload";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { detectAudioMime, titleFromFilename } from "@/lib/audio";
import { formatBytes } from "@/lib/format";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";

/** Reads a file's length with the browser's own decoder; null if the browser can't play it. */
function readDuration(file: File): Promise<number | null> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const audio = new Audio();
    const done = (value: number | null) => {
      URL.revokeObjectURL(url);
      resolve(value);
    };
    audio.preload = "metadata";
    audio.onloadedmetadata = () => done(Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : null);
    audio.onerror = () => done(null);
    audio.src = url;
  });
}

/**
 * Uploads a song or sound to the workspace's private music library. The user confirms they may
 * use it: most commercial songs need a licence, and YouTube may claim or mute Shorts that use them.
 */
export function MusicUpload({
  projectId,
  organizationId,
  onUploaded,
  onCancel,
}: {
  projectId: string;
  organizationId: string;
  onUploaded: (trackId: string) => void;
  onCancel: () => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [rights, setRights] = useState<RightsBasis>("licensed");
  const [confirmed, setConfirmed] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = progress !== null;

  const choose = (next: File | null) => {
    setFile(next);
    setError(null);
    if (next) setTitle(titleFromFilename(next.name));
  };

  const upload = async () => {
    if (!file) return;
    setError(null);
    const mimeType = detectAudioMime(file.name, file.type);
    if (!mimeType) return setError("Use an MP3, WAV, M4A, AAC or OGG file.");
    if (file.size > MAX_AUDIO_BYTES) return setError(`Music files can be up to ${formatBytes(MAX_AUDIO_BYTES)}.`);
    const durationSeconds = await readDuration(file);
    if (!durationSeconds) return setError("This file can't be played. Try another format, such as MP3.");
    if (durationSeconds > 3600) return setError("Music can be up to an hour long.");

    const supabase = createSupabaseBrowserClient();
    const { data } = (await supabase?.auth.getSession()) ?? { data: { session: null } };
    const token = data.session?.access_token;
    if (!supabase || !token) return setError("Please sign in again.");

    const ext = file.name.split(".").pop()?.toLowerCase().replace(/[^a-z0-9]/g, "") || "mp3";
    const storagePath = `${organizationId}/audio/${crypto.randomUUID()}.${ext}`;
    setProgress(0);
    const uploaded = await new Promise<{ ok: true } | { ok: false; error: string }>((resolve) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${process.env.NEXT_PUBLIC_SUPABASE_URL}/storage/v1/object/audio-tracks/${storagePath}`);
      xhr.setRequestHeader("apikey", process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? "");
      xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      xhr.setRequestHeader("Content-Type", mimeType);
      xhr.upload.onprogress = (e) => e.lengthComputable && setProgress(Math.round((e.loaded / e.total) * 100));
      xhr.onerror = () => resolve({ ok: false, error: "The upload was interrupted. Try again." });
      xhr.onload = () =>
        xhr.status >= 200 && xhr.status < 300 ? resolve({ ok: true }) : resolve({ ok: false, error: `Upload failed (${xhr.status}).` });
      xhr.send(file);
    });
    if (!uploaded.ok) {
      setProgress(null);
      return setError(uploaded.error);
    }

    const request: RegisterAudioTrackRequest = {
      projectId,
      title: title.trim() || titleFromFilename(file.name),
      storagePath,
      mimeType,
      sizeBytes: file.size,
      durationSeconds,
      rightsBasis: rights,
      rightsConfirmed: true,
    };
    const result = await registerAudioTrack(request);
    setProgress(null);
    if (!result.ok) return setError(result.error);
    setFile(null);
    setConfirmed(false);
    if (inputRef.current) inputRef.current.value = "";
    onUploaded(result.trackId);
  };

  return (
    <div className="space-y-3 rounded-lg border border-border p-3">
      <div className="space-y-2">
        <Label htmlFor="music-file">Music file</Label>
        <input
          id="music-file"
          ref={inputRef}
          type="file"
          accept="audio/mpeg,audio/wav,audio/mp4,audio/aac,audio/ogg,.mp3,.wav,.m4a,.aac,.ogg"
          disabled={busy}
          onChange={(e) => choose(e.target.files?.[0] ?? null)}
          className="block w-full text-sm text-muted-foreground file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-secondary file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-secondary-foreground"
        />
        {file ? <p className="text-xs text-muted-foreground">{file.name} · {formatBytes(file.size)}</p> : null}
      </div>
      {file ? (
        <div className="space-y-2">
          <Label htmlFor="music-title">Name</Label>
          <Input id="music-title" value={title} maxLength={120} disabled={busy} onChange={(e) => setTitle(e.target.value)} />
        </div>
      ) : null}
      <div className="space-y-2">
        <Label htmlFor="music-rights">Your right to use this music</Label>
        <Select value={rights} onValueChange={(v) => setRights(v as RightsBasis)} disabled={busy}>
          <SelectTrigger id="music-rights" className="w-full"><SelectValue /></SelectTrigger>
          <SelectContent>
            {RIGHTS_BASES.map((b) => (<SelectItem key={b} value={b}>{RIGHTS_LABELS[b]}</SelectItem>))}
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
          I made this music or have a licence to use it in videos. Popular songs usually need a licence, and YouTube
          can block or mute Shorts that use them without one.
        </span>
      </label>
      {busy ? (
        <div className="space-y-1">
          <Progress value={progress} className="h-1.5" aria-label="Music upload progress" />
          <p className="text-xs tabular-nums text-muted-foreground">Uploading… {progress}%</p>
        </div>
      ) : null}
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      <div className="flex gap-2">
        <Button type="button" size="sm" onClick={upload} disabled={!file || !confirmed || busy}>
          {busy ? <Loader2Icon className="animate-spin" data-icon="inline-start" /> : <UploadIcon data-icon="inline-start" />}
          Upload music
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
