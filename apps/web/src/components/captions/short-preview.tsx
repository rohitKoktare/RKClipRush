"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { PauseIcon, PlayIcon, Volume2Icon, VolumeXIcon } from "lucide-react";
import type { CaptionSegment } from "@cliprush/shared-types";
import type { Crop } from "@cliprush/api-contracts";
import { Button } from "@/components/ui/button";
import { CaptionPreview } from "@/components/captions/caption-preview";
import type { CaptionStyle } from "@/lib/captions/presets";
import { musicTimeFor } from "@/lib/audio";
import { captionAt } from "@/lib/captions/segments";

const SAMPLE = "Your captions look like this";

export interface PreviewAudio {
  /** Game audio volume (the browser caps playback at 100%). */
  originalVolume: number;
  music: { url: string; startAt: number; volume: number } | null;
}

/**
 * 9:16 preview of the short: the real source video, cropped the way the render will
 * crop it, looping between the trim handles, with captions drawn at the render's size,
 * position and style. Caption sizes are pixels at 1080x1920, scaled to `heightPx`.
 */
export function ShortPreview({
  sourceUrl,
  range,
  crop,
  style,
  segments,
  heightPx,
  audio,
}: {
  sourceUrl: string | null;
  range: readonly [number, number];
  crop: Crop;
  style: CaptionStyle;
  segments: CaptionSegment[];
  heightPx: number;
  audio?: PreviewAudio;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const musicRef = useRef<HTMLAudioElement>(null);
  const music = audio?.music ?? null;
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(true);
  const [time, setTime] = useState(0); // seconds from the clip start
  const [start, end] = range;

  const seek = useCallback((t: number) => {
    const video = videoRef.current;
    if (video && video.readyState >= 1) video.currentTime = t;
  }, []);

  // Follow the trim handles.
  useEffect(() => seek(start), [start, seek]);
  useEffect(() => seek(Math.max(start, end - 1)), [end, start, seek]);

  // Drive captions from the video clock; loop inside the trim range.
  useEffect(() => {
    const video = videoRef.current;
    if (!video || !playing) return;
    let frame = 0;
    const tick = () => {
      if (video.currentTime >= end || video.currentTime < start - 0.5) video.currentTime = start;
      setTime(Math.max(0, video.currentTime - start));
      const player = musicRef.current;
      if (player && music) {
        // Keep the song in step with the video (it drifts, and the video loops).
        const target = musicTimeFor(video.currentTime, start, music.startAt);
        if (Math.abs(player.currentTime - target) > 0.25) player.currentTime = target;
        if (player.paused) void player.play().catch(() => undefined);
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, start, end, music]);

  // Volumes follow the audio settings; the mute button silences both.
  useEffect(() => {
    if (videoRef.current) videoRef.current.volume = Math.min(1, audio?.originalVolume ?? 1);
    if (musicRef.current) musicRef.current.volume = Math.min(1, music?.volume ?? 0);
  }, [audio?.originalVolume, music?.volume, music?.url]);

  const toggle = () => {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) {
      if (video.currentTime >= end || video.currentTime < start) video.currentTime = start;
      void video.play().then(() => setPlaying(true), () => setPlaying(false));
    } else {
      video.pause();
      musicRef.current?.pause();
      setPlaying(false);
    }
  };

  const active = captionAt(segments, time, style.maxWordsPerLine);
  let text = active ? active.words : segments.length === 0 ? SAMPLE.split(" ") : [];
  let highlight = active ? active.current : 1;
  if (active && style.animation === "pop") {
    // Pop reveals words one at a time, so only the spoken ones are shown.
    text = active.words.slice(0, Math.max(1, active.current + 1));
    highlight = active.current;
  }

  const fit = crop.mode === "fit";
  const balanced = crop.mode === "balanced";
  // Fill and Balanced crop a window that slides with centerX; Balanced is a 4:5 box (1350 of 1920 px tall).
  const videoClass = fit
    ? "absolute inset-0 top-1/2 h-auto w-full -translate-y-1/2"
    : balanced
      ? "absolute inset-x-0 top-1/2 h-[70.3125%] w-full -translate-y-1/2 object-cover"
      : "absolute inset-0 h-full w-full object-cover";
  return (
    <div className="space-y-3">
      <CaptionPreview
        text={text.join(" ")}
        style={{ ...style, maxWordsPerLine: 10 }}
        heightPx={heightPx}
        highlightIndex={highlight}
      >
        {sourceUrl ? (
          <video
            ref={videoRef}
            src={sourceUrl}
            muted={muted}
            playsInline
            preload="metadata"
            onLoadedMetadata={() => seek(start)}
            onEnded={() => {
              musicRef.current?.pause();
              setPlaying(false);
            }}
            className={videoClass}
            style={fit ? undefined : { objectPosition: `${crop.centerX * 100}% 50%` }}
          />
        ) : (
          <div className="absolute inset-x-0 top-3 text-center text-[11px] text-zinc-400">Upload a source video to preview</div>
        )}
      </CaptionPreview>
      {music ? <audio ref={musicRef} src={music.url} muted={muted} preload="auto" className="hidden" /> : null}
      {sourceUrl ? (
        <div className="flex items-center justify-center gap-2">
          <Button type="button" size="sm" variant="secondary" onClick={toggle} aria-label={playing ? "Pause" : "Play"}>
            {playing ? <PauseIcon data-icon="inline-start" /> : <PlayIcon data-icon="inline-start" />}
            {playing ? "Pause" : "Play"}
          </Button>
          <Button
            type="button"
            size="icon-sm"
            variant="ghost"
            onClick={() => setMuted((m) => !m)}
            aria-label={muted ? "Unmute preview" : "Mute preview"}
          >
            {muted ? <VolumeXIcon /> : <Volume2Icon />}
          </Button>
        </div>
      ) : null}
      {fit || balanced ? (
        <p className="text-center text-[11px] text-muted-foreground">The blurred background is added when rendering.</p>
      ) : null}
    </div>
  );
}
