"use client";

import { useState } from "react";
import { InfoIcon } from "lucide-react";
import { CLIP_DURATIONS, type Clip, type ClipDuration } from "@cliprush/shared-types";
import { CaptionPreview } from "@/components/captions/caption-preview";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import {
  CAPTION_POSITIONS,
  CAPTION_PRESETS,
  getCaptionPreset,
  type CaptionPosition,
  type CaptionStyle,
} from "@/lib/captions/presets";
import { applyDurationPreset, clampTrim, editingWindow, type Range } from "@/lib/clip-editing";
import { formatTimestamp } from "@/lib/format";

/**
 * Clip editor (Module F foundation). Trimming and caption styling are fully
 * interactive with a live 9:16 preview. Video playback, transcription and
 * saving are not wired up yet, and the UI says so.
 */
export function ClipEditor({
  clip,
  sourceDuration,
  sampleCaption,
}: {
  clip: Clip;
  sourceDuration: number | null;
  sampleCaption: string;
}) {
  const editWindow = editingWindow([clip.startSeconds, clip.endSeconds], sourceDuration);
  const initialPreset = getCaptionPreset(clip.captionPresetKey) ?? CAPTION_PRESETS[0]!;

  const [range, setRange] = useState<Range>([clip.startSeconds, clip.endSeconds]);
  const [duration, setDuration] = useState<ClipDuration>(clip.targetDuration);
  const [presetKey, setPresetKey] = useState(initialPreset.key);
  const [style, setStyle] = useState<CaptionStyle>(initialPreset.style);
  const [captionText, setCaptionText] = useState(sampleCaption);

  const updateStyle = <K extends keyof CaptionStyle>(key: K, value: CaptionStyle[K]) =>
    setStyle((s) => ({ ...s, [key]: value }));

  const selectPreset = (key: string) => {
    const preset = getCaptionPreset(key);
    if (!preset) return;
    setPresetKey(key);
    setStyle(preset.style);
  };

  const length = range[1] - range[0];

  return (
    <div className="grid gap-6 xl:grid-cols-[auto_1fr]">
      <div className="space-y-3">
        <CaptionPreview text={captionText} style={style} heightPx={560}>
          <div className="absolute inset-x-0 top-3 text-center text-[11px] text-zinc-400">
            Preview frame · no rendered video yet
          </div>
        </CaptionPreview>
        <p className="text-center text-xs text-muted-foreground">Output 1080 × 1920 · H.264 MP4</p>
      </div>

      <div className="min-w-0 space-y-6">
        <Card>
          <CardHeader>
            <CardTitle>Timeline</CardTitle>
            <CardDescription>
              Trim within ±30 s of the detected moment. Clips stay between 3 s and the selected length.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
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
                    setRange((r) => applyDurationPreset(r, d, editWindow));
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
              onValueChange={(v) => {
                if (v.length === 2) setRange((prev) => clampTrim(prev, [v[0]!, v[1]!], editWindow, duration));
              }}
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
            <CardTitle>Captions</CardTitle>
            <CardDescription>Choose a preset, then adjust. Sample text stands in until transcription exists.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-5 md:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="preset">Preset</Label>
              <Select value={presetKey} onValueChange={selectPreset}>
                <SelectTrigger id="preset" className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {CAPTION_PRESETS.map((p) => (
                    <SelectItem key={p.key} value={p.key}>
                      {p.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <Label htmlFor="position">Position</Label>
              <Select value={style.position} onValueChange={(v) => updateStyle("position", v as CaptionPosition)}>
                <SelectTrigger id="position" className="w-full capitalize">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {CAPTION_POSITIONS.map((p) => (
                    <SelectItem key={p} value={p} className="capitalize">
                      {p}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-3">
              <Label>Font size · {style.fontSize}px</Label>
              <Slider
                min={32}
                max={120}
                step={2}
                value={[style.fontSize]}
                onValueChange={(v) => updateStyle("fontSize", v[0] ?? style.fontSize)}
                aria-label="Font size"
              />
            </div>

            <div className="space-y-3">
              <Label>Outline · {style.outlineWidth}px</Label>
              <Slider
                min={0}
                max={16}
                step={1}
                value={[style.outlineWidth]}
                onValueChange={(v) => updateStyle("outlineWidth", v[0] ?? style.outlineWidth)}
                aria-label="Outline width"
              />
            </div>

            <ColorField label="Text colour" value={style.textColor} onChange={(v) => updateStyle("textColor", v)} />
            <ColorField
              label="Highlight colour"
              value={style.highlightColor}
              onChange={(v) => updateStyle("highlightColor", v)}
            />
            <ColorField
              label="Outline colour"
              value={style.outlineColor}
              onChange={(v) => updateStyle("outlineColor", v)}
            />

            <div className="flex items-center justify-between gap-3 self-end rounded-md border border-border px-3 py-2">
              <Label htmlFor="uppercase">Uppercase</Label>
              <Switch
                id="uppercase"
                checked={style.uppercase}
                onCheckedChange={(checked) => updateStyle("uppercase", checked)}
              />
            </div>

            <div className="space-y-2 md:col-span-2">
              <Label htmlFor="caption-text">Caption text</Label>
              <Textarea
                id="caption-text"
                value={captionText}
                maxLength={500}
                onChange={(e) => setCaptionText(e.target.value)}
                rows={2}
              />
            </div>
          </CardContent>
        </Card>

        <div className="flex items-center justify-between gap-4 rounded-lg border border-dashed border-border px-4 py-3">
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <InfoIcon className="size-4 shrink-0" aria-hidden />
            Saving edits and rendering arrive in later milestones. Changes here are not stored.
          </p>
          <Button disabled>Render clip</Button>
        </div>
      </div>
    </div>
  );
}

function ColorField({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  const id = `color-${label.toLowerCase().replace(/\s+/g, "-")}`;
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <div className="flex items-center gap-2">
        <input
          id={id}
          type="color"
          value={value}
          onChange={(e) => onChange(e.target.value.toUpperCase())}
          className="size-8 cursor-pointer rounded-md border border-input bg-transparent p-0.5"
        />
        <Input
          aria-label={`${label} hex`}
          value={value}
          onChange={(e) => {
            if (/^#[0-9a-fA-F]{6}$/.test(e.target.value)) onChange(e.target.value.toUpperCase());
          }}
          className="font-mono"
          maxLength={7}
        />
      </div>
    </div>
  );
}
