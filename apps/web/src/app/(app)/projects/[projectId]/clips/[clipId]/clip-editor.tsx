"use client";

import { useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { AudioLinesIcon, CheckCircle2Icon, ClapperboardIcon, DownloadIcon, Loader2Icon, MicIcon, MicOffIcon, PlusIcon, SaveIcon, Trash2Icon } from "lucide-react";
import { toast } from "sonner";
import { CLIP_DURATIONS, type CaptionSegment, type ClipDetail, type ClipDuration, type ProcessingJob, type SourceVideo } from "@cliprush/shared-types";
import { CAPTION_ANIMATIONS, CAPTION_POSITIONS, readAudioSettings, type AudioSettings, type CaptionStyle, type Crop } from "@cliprush/api-contracts";
import { saveCaptionTemplate } from "@/app/(app)/caption-templates/actions";
import { startProjectJob } from "@/app/(app)/projects/[projectId]/actions";
import { AudioPanel } from "@/components/audio/audio-panel";
import { ScriptWriter, type ScriptWriterCapability } from "@/components/captions/script-writer";
import { ShortPreview } from "@/components/captions/short-preview";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { evenWords, newSegment, shiftSegments, withText, withTimes } from "@/lib/captions/segments";
import { applyDurationPreset, clampTrim, editingWindow, type Range } from "@/lib/clip-editing";
import type { AudioTrackWithUrl, CaptionTemplate } from "@/lib/data/clips";
import { formatTimestamp } from "@/lib/format";
import { saveCaptions, updateClip } from "./actions";

const ANIMATION_LABELS = { none: "Plain", pop: "Pop in", karaoke: "Karaoke sweep" } as const;

export interface ClipEditorProps {
  clip: ClipDetail;
  projectId: string;
  organizationId: string;
  /** The workspace's music library, with signed URLs for previewing. */
  audioTracks: AudioTrackWithUrl[];
  /** Whether the worker has an AI script provider configured. */
  scriptWriter: ScriptWriterCapability;
  templates: CaptionTemplate[];
  source: SourceVideo | null;
  /** Short-lived signed URL of the source video, for the preview. */
  sourceUrl: string | null;
  initialCaptions: CaptionSegment[];
  jobs: ProcessingJob[];
  renderUrl: string | null;
  downloadUrl: string | null;
  /** Thumbnail shown before the rendered short is played. */
  posterUrl: string | null;
  /** False in demo mode: the editor works, but nothing can be saved or rendered. */
  persistence: boolean;
}

/**
 * Short editor: trim, framing (fill or fit), caption style with a live preview of the real
 * video, caption text editing, then generate captions and render a 1080x1920 MP4.
 */
export function ClipEditor({
  clip,
  projectId,
  organizationId,
  audioTracks,
  scriptWriter,
  templates,
  source,
  sourceUrl,
  initialCaptions,
  jobs,
  renderUrl,
  downloadUrl,
  posterUrl,
  persistence,
}: ClipEditorProps) {
  const router = useRouter();
  const [busy, startTransition] = useTransition();
  const sourceDuration = source?.durationSeconds ?? null;
  const editWindow = editingWindow([clip.startSeconds, clip.endSeconds], sourceDuration);
  const firstTemplate = templates.find((t) => t.id === clip.captionTemplateId) ?? templates.find((t) => t.key === clip.captionPresetKey) ?? templates[0]!;

  const [title, setTitle] = useState(clip.title);
  const [range, setRange] = useState<Range>([clip.startSeconds, clip.endSeconds]);
  const [duration, setDuration] = useState<ClipDuration>(clip.targetDuration);
  const [templateId, setTemplateId] = useState(firstTemplate.id);
  const [style, setStyle] = useState<CaptionStyle>({ ...firstTemplate.style, ...(clip.captionStyle as Partial<CaptionStyle>) });
  const [crop, setCrop] = useState<Crop>(clip.crop);
  const [segments, setSegments] = useState<CaptionSegment[]>(initialCaptions);
  const [audio, setAudio] = useState<AudioSettings>(() => readAudioSettings(clip.audio));
  const [dirty, setDirty] = useState(false);
  const [templateName, setTemplateName] = useState("");
  const [savingTemplate, setSavingTemplate] = useState(false);

  const touch = () => setDirty(true);
  const updateStyle = <K extends keyof CaptionStyle>(key: K, value: CaptionStyle[K]) => {
    setStyle((s) => ({ ...s, [key]: value }));
    touch();
  };

  const selectTemplate = (id: string) => {
    const template = templates.find((t) => t.id === id);
    if (!template) return;
    setTemplateId(id);
    setStyle(template.style);
    touch();
  };

  /** Saves the current caption style as a reusable workspace template and selects it. */
  const saveTemplate = async () => {
    setSavingTemplate(true);
    const result = await saveCaptionTemplate({ organizationId, name: templateName, style });
    setSavingTemplate(false);
    if (!result.ok) {
      toast.error(result.error);
      return;
    }
    setTemplateId(result.templateId);
    setTemplateName("");
    touch();
    toast.success("Template saved. It's now in the Style list for every short.");
    router.refresh();
  };

  const changeRange = (next: Range) => {
    // Captions are timed from the clip start, so they follow the start handle.
    const delta = next[0] - range[0];
    if (delta !== 0) setSegments((segs) => shiftSegments(segs, delta, next[1] - next[0]));
    setRange(next);
    touch();
  };

  const length = range[1] - range[0];

  const addCaption = () => {
    const next = newSegment(segments, length);
    if (!next) {
      toast.info("There's no room left in this short for another caption.");
      return;
    }
    setSegments((all) => [...all, next]);
    touch();
  };
  /** Marks one caption to be read by the voiceover (or not); turning one on also turns the voiceover on. */
  const toggleVoiced = (index: number) => {
    const next = !segments[index]?.voiced;
    setSegments((all) => all.map((s, j) => (j === index ? { ...s, voiced: next } : s)));
    if (next && !audio.voiceover.enabled) {
      setAudio((a) => ({ ...a, voiceover: { ...a.voiceover, enabled: true } }));
      toast.info("Voiceover turned on. Pick the voice in Audio below.");
    }
    touch();
  };

  const rendering = jobs.some((j) => j.type === "clip_render" && (j.status === "queued" || j.status === "running"));
  const captioning = jobs.some((j) => j.type === "caption_generate" && (j.status === "queued" || j.status === "running"));
  const sourceReady = source?.status === "ready";
  const blockedReason = !persistence ? "Not available in demo mode." : !sourceReady ? "Upload and process a source video first." : undefined;

  /** Saves the clip and its captions. Returns true on success. */
  const save = async (): Promise<boolean> => {
    if (!persistence) return false;
    const clean = segments.filter((s) => s.text.trim().length > 0 && s.end > s.start);
    const clipResult = await updateClip({
      clipId: clip.id,
      title,
      startSeconds: range[0],
      endSeconds: range[1],
      targetDuration: duration,
      captionTemplateId: templates.some((t) => t.id === templateId && t.id !== t.key) ? templateId : null,
      captionStyle: style,
      crop,
      audio,
    });
    if (!clipResult.ok) {
      toast.error(clipResult.error);
      return false;
    }
    const captionResult = await saveCaptions({ clipId: clip.id, segments: clean });
    if (!captionResult.ok) {
      toast.error(captionResult.error);
      return false;
    }
    setDirty(false);
    return true;
  };

  const run = (type: "caption_generate" | "clip_render") =>
    startTransition(async () => {
      if (type === "caption_generate" && segments.length > 0 && !window.confirm("Generating captions replaces the current ones. Continue?")) return;
      // The worker reads the saved clip, so save first.
      if (!(await save())) return;
      const result = await startProjectJob({
        projectId,
        type,
        requestId: crypto.randomUUID(),
        targetId: clip.id,
        // A short with no captions listens for speech first, so one click gives a captioned short.
        autoCaptions: type === "clip_render" && segments.length === 0 ? true : undefined,
      });
      if (!result.ok) toast.error(result.error);
      else if (!result.dispatched) toast.warning("Queued. The worker is unreachable; it starts when it's back.");
      else if (type === "clip_render") {
        toast.success(segments.length === 0 ? "Listening for speech, then rendering…" : "Rendering your short…");
      } else toast.success("Listening to the audio…");
      router.refresh();
    });

  const musicTrack = audio.music ? audioTracks.find((t) => t.id === audio.music?.trackId) : undefined;
  const previewMusic =
    audio.music && musicTrack?.url ? { url: musicTrack.url, startAt: audio.music.startAt, volume: audio.music.volume } : null;

  const latest = (type: ProcessingJob["type"]) => jobs.find((j) => j.type === type);
  const captionJob = latest("caption_generate");
  const scriptJob = latest("script_generate");

  /** Replaces the captions with an AI draft the creator accepted; the voice reads every line. */
  const applyScript = (lines: { start: number; end: number; text: string }[]) => {
    if (segments.some((s) => s.text.trim()) && !window.confirm("Replace the current captions with this script?")) return;
    setSegments(
      lines
        .filter((l) => l.end > l.start && l.start < length)
        .map((l) => {
          const end = Math.min(l.end, length);
          return { start: l.start, end, text: l.text, words: evenWords(l.text, l.start, end), voiced: true };
        }),
    );
    setAudio((a) => ({ ...a, voiceover: { ...a.voiceover, enabled: true } }));
    touch();
    toast.success("Script added as captions, voiceover on. Edit any line, then Render.");
  };
  const renderJob = latest("clip_render");

  return (
    <div className="grid gap-6 xl:grid-cols-[auto_1fr]">
      <div className="xl:sticky xl:top-24 xl:self-start">
        <ShortPreview
          sourceUrl={sourceUrl}
          range={range}
          crop={crop}
          style={style}
          segments={segments}
          heightPx={560}
          audio={{ originalVolume: audio.originalVolume, music: previewMusic }}
        />
        {audio.voiceover.enabled ? (
          <p className="mt-2 text-center text-[11px] text-muted-foreground">The voiceover is added when you render.</p>
        ) : null}
        <p className="mt-3 text-center text-xs text-muted-foreground">Output 1080 × 1920 · H.264 MP4 · 30 or 60 fps from the source</p>
      </div>

      <div className="min-w-0 space-y-6">
        <Card>
          <CardHeader>
            <CardTitle>Moment</CardTitle>
            <CardDescription>Trim within 30 s either side of where the moment was found. A short is 3 to 60 seconds.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="space-y-2">
              <Label htmlFor="title">Title</Label>
              <Input id="title" value={title} maxLength={120} onChange={(e) => { setTitle(e.target.value); touch(); }} />
            </div>
            <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Target length">
              {CLIP_DURATIONS.map((d) => (
                <Button
                  key={d}
                  type="button"
                  size="sm"
                  role="radio"
                  aria-checked={duration === d}
                  variant={duration === d ? "default" : "outline"}
                  onClick={() => {
                    setDuration(d);
                    changeRange(applyDurationPreset(range, d, editWindow));
                  }}
                >
                  {d}s
                </Button>
              ))}
            </div>
            <Slider
              min={editWindow[0]}
              max={editWindow[1]}
              step={0.1}
              value={[range[0], range[1]]}
              minStepsBetweenThumbs={1}
              onValueChange={(v) => v.length === 2 && changeRange(clampTrim(range, [v[0]!, v[1]!], editWindow, duration))}
              aria-label="Trim range"
            />
            <div className="flex justify-between text-xs tabular-nums text-muted-foreground">
              <span>{formatTimestamp(editWindow[0])}</span>
              <span className="text-foreground">
                {formatTimestamp(range[0])} → {formatTimestamp(range[1])} · {length.toFixed(1)}s
              </span>
              <span>{formatTimestamp(editWindow[1])}</span>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Framing</CardTitle>
            <CardDescription>A 16:9 stream has to become a tall 9:16 video. Pick how.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Framing">
              {(
                [
                  ["fill", "Fill the screen", "Crops to a tall 9:16 strip. Biggest picture, but enlarged the most (softest)."],
                  ["balanced", "Balanced", "A 4:5 window over a blurred copy. Shows more and stays sharper. Recommended."],
                  ["fit", "Fit the whole frame", "Keeps everything, on a blurred copy of itself. Sharpest, smallest."],
                ] as const
              ).map(([mode, label, hint]) => (
                <button
                  key={mode}
                  type="button"
                  role="radio"
                  aria-checked={crop.mode === mode}
                  onClick={() => { setCrop((c) => ({ ...c, mode })); touch(); }}
                  className={`rounded-lg border p-3 text-left transition-colors ${crop.mode === mode ? "border-primary bg-primary/10" : "border-border hover:bg-muted/50"}`}
                >
                  <span className="block text-sm font-medium">{label}</span>
                  <span className="block text-xs text-muted-foreground">{hint}</span>
                </button>
              ))}
            </div>
            {crop.mode !== "fit" ? (
              <div className="space-y-3">
                <Label>Horizontal position · {Math.round(crop.centerX * 100)}%</Label>
                <Slider
                  min={0}
                  max={100}
                  step={1}
                  value={[Math.round(crop.centerX * 100)]}
                  onValueChange={(v) => { setCrop((c) => ({ ...c, centerX: (v[0] ?? 50) / 100 })); touch(); }}
                  aria-label="Horizontal position of the crop"
                />
                <p className="text-xs text-muted-foreground">Slide left or right to keep the action in frame.</p>
              </div>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Captions</CardTitle>
            <CardDescription>Pick a style, then adjust size, position, colours and outline. The preview matches the render.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-5 md:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="preset">Style</Label>
              <Select value={templateId} onValueChange={selectTemplate}>
                <SelectTrigger id="preset" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {templates.map((t) => (<SelectItem key={t.id} value={t.id}>{t.name}</SelectItem>))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="animation">Animation</Label>
              <Select value={style.animation} onValueChange={(v) => updateStyle("animation", v as CaptionStyle["animation"])}>
                <SelectTrigger id="animation" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {CAPTION_ANIMATIONS.map((a) => (<SelectItem key={a} value={a}>{ANIMATION_LABELS[a]}</SelectItem>))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="position">Position</Label>
              <Select value={style.position} onValueChange={(v) => updateStyle("position", v as CaptionStyle["position"])}>
                <SelectTrigger id="position" className="w-full capitalize"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {CAPTION_POSITIONS.map((p) => (<SelectItem key={p} value={p} className="capitalize">{p}</SelectItem>))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex items-center justify-between gap-3 self-end rounded-md border border-border px-3 py-2">
              <Label htmlFor="uppercase">Uppercase</Label>
              <Switch id="uppercase" checked={style.uppercase} onCheckedChange={(c) => updateStyle("uppercase", c)} />
            </div>
            <div className="space-y-3">
              <Label>Size · {style.fontSize}px</Label>
              <Slider min={32} max={140} step={2} value={[style.fontSize]} onValueChange={(v) => updateStyle("fontSize", v[0] ?? style.fontSize)} aria-label="Caption size" />
            </div>
            <div className="space-y-3">
              <Label>Words per line · {style.maxWordsPerLine}</Label>
              <Slider min={1} max={8} step={1} value={[style.maxWordsPerLine]} onValueChange={(v) => updateStyle("maxWordsPerLine", v[0] ?? style.maxWordsPerLine)} aria-label="Words per line" />
            </div>
            <div className="space-y-3">
              <Label>Outline · {style.outlineWidth}px</Label>
              <Slider min={0} max={16} step={1} value={[style.outlineWidth]} onValueChange={(v) => updateStyle("outlineWidth", v[0] ?? style.outlineWidth)} aria-label="Outline width" />
            </div>
            <ColorField label="Text colour" value={style.textColor} onChange={(v) => updateStyle("textColor", v)} />
            <ColorField label="Highlight colour" value={style.highlightColor} onChange={(v) => updateStyle("highlightColor", v)} />
            <ColorField label="Outline colour" value={style.outlineColor} onChange={(v) => updateStyle("outlineColor", v)} />
            <div className="space-y-2 md:col-span-2">
              <Label htmlFor="template-name">Save this look as a template</Label>
              <div className="flex flex-wrap gap-2">
                <Input
                  id="template-name"
                  value={templateName}
                  maxLength={80}
                  placeholder="e.g. My hype style"
                  className="max-w-xs"
                  onChange={(e) => setTemplateName(e.target.value)}
                />
                <Button
                  type="button"
                  variant="outline"
                  disabled={!persistence || savingTemplate || !templateName.trim()}
                  onClick={() => void saveTemplate()}
                >
                  {savingTemplate ? <Loader2Icon className="animate-spin" data-icon="inline-start" /> : <SaveIcon data-icon="inline-start" />}
                  Save template
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">
                Saves size, position, colours, outline, animation and words per line for reuse on any short in this workspace.
              </p>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Caption text</CardTitle>
            <CardDescription>
              Captions come from the speech in your video (open-source Whisper on this machine, no API key). Fix any
              mistakes here. Editing a line re-spaces its words evenly.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <Button type="button" variant="secondary" size="sm" disabled={busy || captioning || Boolean(blockedReason)} onClick={() => run("caption_generate")}>
                {captioning ? <Loader2Icon className="animate-spin" data-icon="inline-start" /> : <AudioLinesIcon data-icon="inline-start" />}
                {segments.length > 0 ? "Regenerate captions" : "Generate captions"}
              </Button>
              {blockedReason ? <span className="text-xs text-muted-foreground">{blockedReason}</span> : null}
            </div>
            <JobProgress job={captionJob} label="Captions" />
            <ScriptWriter
              projectId={projectId}
              clipId={clip.id}
              capability={scriptWriter}
              job={scriptJob}
              disabledReason={!persistence ? "Not available in demo mode." : undefined}
              onUse={applyScript}
            />
            {segments.length === 0 ? (
              <p className="rounded-md bg-warning/10 px-3 py-2 text-sm text-warning">
                No captions yet, so the preview shows sample text. Click Generate captions to review them first, or just
                Render: it listens for speech automatically. If nobody speaks in this moment (music or game sounds
                only), no captions are found. Use Add caption to type your own.
              </p>
            ) : (
              <ul className="space-y-3">
                {segments.map((seg, i) => (
                  <li key={i} className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                      <label className="flex items-center gap-1">
                        from
                        <Input
                          type="number"
                          step={0.1}
                          min={0}
                          value={seg.start}
                          aria-label={`Caption ${i + 1} start (seconds)`}
                          className="h-7 w-20 px-2 text-xs tabular-nums"
                          onChange={(e) => { setSegments((all) => all.map((s, j) => (j === i ? withTimes(s, Number(e.target.value), s.end, length) : s))); touch(); }}
                        />
                      </label>
                      <label className="flex items-center gap-1">
                        to
                        <Input
                          type="number"
                          step={0.1}
                          min={0}
                          value={seg.end}
                          aria-label={`Caption ${i + 1} end (seconds)`}
                          className="h-7 w-20 px-2 text-xs tabular-nums"
                          onChange={(e) => { setSegments((all) => all.map((s, j) => (j === i ? withTimes(s, s.start, Number(e.target.value), length) : s))); touch(); }}
                        />
                      </label>
                      <span>s into the short</span>
                      <Button
                        type="button"
                        size="sm"
                        variant={seg.voiced ? "secondary" : "ghost"}
                        className={`ml-auto h-7 gap-1 px-2 text-xs ${seg.voiced ? "text-primary" : "text-muted-foreground"}`}
                        aria-pressed={Boolean(seg.voiced)}
                        aria-label={`Speak caption ${i + 1} in the voiceover`}
                        title={seg.voiced ? "The voiceover reads this line" : "Not spoken (shown on screen only)"}
                        onClick={() => toggleVoiced(i)}
                      >
                        {seg.voiced ? <MicIcon /> : <MicOffIcon />}
                        {seg.voiced ? "Spoken" : "Speak"}
                      </Button>
                      <Button
                        type="button"
                        size="icon-xs"
                        variant="ghost"
                        aria-label={`Delete caption ${i + 1}`}
                        onClick={() => { setSegments((all) => all.filter((_, j) => j !== i)); touch(); }}
                      >
                        <Trash2Icon />
                      </Button>
                    </div>
                    <Textarea
                      value={seg.text}
                      rows={2}
                      maxLength={500}
                      aria-label={`Caption ${i + 1}`}
                      onChange={(e) => { setSegments((all) => all.map((s, j) => (j === i ? withText(s, e.target.value) : s))); touch(); }}
                    />
                  </li>
                ))}
              </ul>
            )}
            <Button type="button" variant="outline" size="sm" onClick={addCaption}>
              <PlusIcon data-icon="inline-start" /> Add caption
            </Button>
          </CardContent>
        </Card>

        <AudioPanel
          value={audio}
          onChange={(next) => { setAudio(next); touch(); }}
          tracks={audioTracks}
          projectId={projectId}
          organizationId={organizationId}
          shortSeconds={length}
          captionCount={segments.filter((s) => s.text.trim()).length}
          voicedCount={segments.filter((s) => s.voiced && s.text.trim()).length}
          persistence={persistence}
        />

        <Card>
          <CardHeader>
            <CardTitle>Render</CardTitle>
            <CardDescription>Cuts the moment, frames it for 9:16, burns in the captions, mixes the audio and exports an MP4.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <Button type="button" variant="outline" disabled={busy || !dirty || !persistence} onClick={() => startTransition(async () => { if (await save()) { toast.success("Saved."); router.refresh(); } })}>
                <SaveIcon data-icon="inline-start" /> Save changes
              </Button>
              <Button type="button" disabled={busy || rendering || Boolean(blockedReason)} onClick={() => run("clip_render")}>
                {rendering ? <Loader2Icon className="animate-spin" data-icon="inline-start" /> : <ClapperboardIcon data-icon="inline-start" />}
                {clip.status === "rendered" ? "Render again" : "Render short"}
              </Button>
              {dirty ? <span className="text-xs text-warning">Unsaved changes</span> : null}
            </div>
            <JobProgress job={renderJob} label="Render" />
            {clip.status === "failed" && clip.errorMessage ? (
              <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">{clip.errorMessage}</p>
            ) : null}
            {clip.status === "rendered" && renderUrl ? (
              <div className="space-y-3 rounded-lg border border-border p-4">
                <p className="flex items-center gap-2 text-sm font-medium text-success">
                  <CheckCircle2Icon className="size-4" aria-hidden /> Your short is ready
                  {dirty ? <span className="text-xs font-normal text-warning">· out of date, render again to apply your changes</span> : null}
                </p>
                {segments.length === 0 ? (
                  <p className="text-xs text-warning">
                    This short has no captions: no speech was found in this moment. Add your own text below, then render again.
                  </p>
                ) : null}
                <video src={renderUrl} poster={posterUrl ?? undefined} controls playsInline preload="metadata" className="mx-auto aspect-[9/16] max-h-[28rem] rounded-lg bg-black" />
                {downloadUrl ? (
                  <Button asChild>
                    <a href={downloadUrl} download>
                      <DownloadIcon data-icon="inline-start" /> Download MP4
                    </a>
                  </Button>
                ) : null}
              </div>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function JobProgress({ job, label }: { job: ProcessingJob | undefined; label: string }) {
  if (!job || job.status === "succeeded") return null;
  const active = job.status === "queued" || job.status === "running";
  return (
    <div className="space-y-1">
      {active ? <Progress value={job.progress} className="h-1.5" aria-label={`${label} progress`} /> : null}
      <p className={`text-xs ${job.status === "failed" ? "text-destructive" : "text-muted-foreground"}`}>
        {label}: {job.status === "failed" ? (job.errorMessage ?? "failed") : `${job.stage ?? "waiting for the worker"} · ${job.progress}%`}
      </p>
    </div>
  );
}

function ColorField({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  const id = `color-${label.toLowerCase().replace(/\s+/g, "-")}`;
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <div className="flex items-center gap-2">
        <input id={id} type="color" value={value} onChange={(e) => onChange(e.target.value.toUpperCase())} className="size-8 cursor-pointer rounded-md border border-input bg-transparent p-0.5" />
        <Input
          aria-label={`${label} hex`}
          value={value}
          onChange={(e) => { if (/^#[0-9a-fA-F]{6}$/.test(e.target.value)) onChange(e.target.value.toUpperCase()); }}
          className="font-mono"
          maxLength={7}
        />
      </div>
    </div>
  );
}
