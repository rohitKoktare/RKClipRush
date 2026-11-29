"use client";

import { useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { Loader2Icon, SparklesIcon } from "lucide-react";
import { toast } from "sonner";
import { SCRIPT_TONES, scriptResultSchema, type ScriptResult, type ScriptTone } from "@cliprush/api-contracts";
import type { ProcessingJob } from "@cliprush/shared-types";
import { startProjectJob } from "@/app/(app)/projects/[projectId]/actions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { formatTimestamp } from "@/lib/format";

export interface ScriptWriterCapability {
  available: boolean;
  provider: string | null;
  model: string | null;
  paid: boolean;
}

const TONE_LABELS: Record<ScriptTone, string> = {
  hype: "Hype",
  funny: "Funny",
  dramatic: "Dramatic",
  informative: "Informative",
  chill: "Chill",
};

/**
 * Drafts a voiceover script with AI. The draft is only shown here: nothing changes until the
 * creator clicks Use this script, and then the lines are ordinary captions they can edit.
 */
export function ScriptWriter({
  projectId,
  clipId,
  capability,
  job,
  disabledReason,
  onUse,
}: {
  projectId: string;
  clipId: string;
  capability: ScriptWriterCapability;
  /** Latest script_generate job for this short, if any. */
  job: ProcessingJob | undefined;
  disabledReason?: string;
  onUse: (lines: ScriptResult["lines"]) => void;
}) {
  const router = useRouter();
  const [tone, setTone] = useState<ScriptTone>("hype");
  const [hint, setHint] = useState("");
  const [busy, startTransition] = useTransition();
  const [usedJobId, setUsedJobId] = useState<string | null>(null);

  const running = job?.status === "queued" || job?.status === "running";
  const parsed = job?.status === "succeeded" ? scriptResultSchema.safeParse(job.result) : null;
  const draft = parsed?.success && job && job.id !== usedJobId ? parsed.data : null;
  const off = !capability.available
    ? "AI scripts are off. Set SCRIPT_PROVIDER (anthropic with ANTHROPIC_API_KEY, or ollama) on the worker."
    : undefined;
  const blocked = disabledReason ?? off;

  const write = () =>
    startTransition(async () => {
      const result = await startProjectJob({
        projectId,
        type: "script_generate",
        requestId: crypto.randomUUID(),
        targetId: clipId,
        script: { tone, hint: hint.trim() || undefined },
      });
      if (!result.ok) toast.error(result.error);
      else if (!result.dispatched) toast.warning("Queued. The worker is unreachable; it starts when it's back.");
      router.refresh();
    });

  return (
    <div className="space-y-3 rounded-lg border border-primary/30 bg-primary/5 p-3">
      <div className="flex items-center gap-2 text-sm font-medium">
        <SparklesIcon className="size-4 text-primary" aria-hidden /> Write a voiceover script with AI
      </div>
      <div className="grid gap-3 sm:grid-cols-[10rem_1fr]">
        <div className="space-y-1">
          <Label htmlFor="script-tone">Tone</Label>
          <Select value={tone} onValueChange={(v) => setTone(v as ScriptTone)}>
            <SelectTrigger id="script-tone" className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              {SCRIPT_TONES.map((t) => (<SelectItem key={t} value={t}>{TONE_LABELS[t]}</SelectItem>))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="script-hint">What happens in this moment? (optional, helps a lot)</Label>
          <Input
            id="script-hint"
            value={hint}
            maxLength={300}
            placeholder="e.g. a tiger jumps a guy in a mansion garden"
            onChange={(e) => setHint(e.target.value)}
          />
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" size="sm" disabled={busy || running || Boolean(blocked)} onClick={write}>
          {busy || running ? <Loader2Icon className="animate-spin" data-icon="inline-start" /> : <SparklesIcon data-icon="inline-start" />}
          {running ? "Writing…" : draft ? "Write another" : "Write script"}
        </Button>
        {blocked ? <span className="text-xs text-muted-foreground">{blocked}</span> : null}
      </div>
      {capability.available && !disabledReason ? (
        <p className="text-xs text-muted-foreground">
          The AI can&apos;t see the video: it writes from the titles, your hint and any speech already transcribed here
          (text only, sent to {capability.provider === "anthropic" ? "Anthropic" : "your local model"}
          {capability.model ? `, ${capability.model}` : ""}).
          {capability.paid ? " Billed per script by the Anthropic API." : " Free: runs on your machine."} You review
          every line before it is used.
        </p>
      ) : null}
      {job?.status === "failed" ? (
        <p role="alert" className="text-sm text-destructive">{job.errorMessage ?? "Writing the script failed."}</p>
      ) : null}
      {draft ? (
        <div className="space-y-2 rounded-md border border-border bg-background p-3">
          <ol className="space-y-1 text-sm">
            {draft.lines.map((line, i) => (
              <li key={i} className="flex gap-2">
                <span className="w-20 shrink-0 text-xs tabular-nums text-muted-foreground">
                  {formatTimestamp(line.start)}–{formatTimestamp(line.end)}
                </span>
                <span>{line.text}</span>
              </li>
            ))}
          </ol>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              onClick={() => {
                onUse(draft.lines);
                setUsedJobId(job!.id);
              }}
            >
              Use this script
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setUsedJobId(job!.id)}>
              Discard
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            Use this script replaces the captions below with these lines, marks them Spoken and turns the voiceover on.
            Edit any line afterwards.
          </p>
        </div>
      ) : null}
    </div>
  );
}
