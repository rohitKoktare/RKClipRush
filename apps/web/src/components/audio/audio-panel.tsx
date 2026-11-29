"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { MicIcon, MusicIcon, PauseIcon, PlayIcon, PlusIcon, Trash2Icon } from "lucide-react";
import { toast } from "sonner";
import { VOICES, type AudioSettings, type VoiceId } from "@cliprush/api-contracts";
import { deleteAudioTrack } from "@/app/(app)/projects/[projectId]/actions";
import { MusicUpload } from "@/components/audio/music-upload";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { maxMusicStart } from "@/lib/audio";
import type { AudioTrackWithUrl } from "@/lib/data/clips";
import { formatTimestamp } from "@/lib/format";

const NO_MUSIC = "none";

function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

/**
 * The short's sound: game audio volume, optional background music (pick which part of the song),
 * and an optional voiceover that reads the captions aloud. Changes apply when the short is rendered.
 */
export function AudioPanel({
  value,
  onChange,
  tracks,
  projectId,
  organizationId,
  shortSeconds,
  captionCount,
  voicedCount,
  persistence,
}: {
  value: AudioSettings;
  onChange: (next: AudioSettings) => void;
  tracks: AudioTrackWithUrl[];
  projectId: string;
  organizationId: string;
  shortSeconds: number;
  captionCount: number;
  /** Captions marked to be spoken. */
  voicedCount: number;
  persistence: boolean;
}) {
  const router = useRouter();
  const [uploading, setUploading] = useState(false);
  const [listening, setListening] = useState(false);
  const listenRef = useRef<HTMLAudioElement>(null);
  const music = value.music;
  const track = music ? tracks.find((t) => t.id === music.trackId) : undefined;
  const voice = value.voiceover;

  // Stop the "listen" player when the selection changes (its onPause clears `listening`).
  useEffect(() => {
    listenRef.current?.pause();
  }, [music?.trackId, music?.startAt]);

  const set = (patch: Partial<AudioSettings>) => onChange({ ...value, ...patch });
  const setMusic = (patch: Partial<NonNullable<AudioSettings["music"]>>) => music && set({ music: { ...music, ...patch } });
  const setVoice = (patch: Partial<AudioSettings["voiceover"]>) => set({ voiceover: { ...voice, ...patch } });

  const chooseTrack = (id: string) => {
    if (id === NO_MUSIC) return set({ music: null });
    set({ music: { trackId: id, startAt: 0, volume: music?.volume ?? 0.3, fadeOut: music?.fadeOut ?? true } });
  };

  const listen = () => {
    const player = listenRef.current;
    if (!player || !music) return;
    if (!player.paused) {
      player.pause();
      setListening(false);
      return;
    }
    player.currentTime = music.startAt;
    player.volume = Math.min(1, music.volume);
    void player.play().then(() => setListening(true), () => setListening(false));
  };

  const removeTrack = async () => {
    if (!track || !window.confirm(`Delete "${track.title}" from your music? Shorts that use it will render without music.`)) return;
    const result = await deleteAudioTrack(track.id);
    if (!result.ok) return toast.error(result.error);
    set({ music: null });
    toast.success("Music deleted.");
    router.refresh();
  };

  const startMax = track ? maxMusicStart(track.durationSeconds, shortSeconds) : 0;
  const musicEnd = music && track ? Math.min(track.durationSeconds, music.startAt + shortSeconds) : 0;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Audio</CardTitle>
        <CardDescription>
          Mix the game sound with background music and a voice that reads your captions. Applied when you render.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <section className="space-y-3">
          <div className="flex items-center justify-between gap-3">
            <Label>Game audio · {value.originalVolume === 0 ? "muted" : percent(value.originalVolume)}</Label>
            <Button type="button" size="sm" variant="ghost" onClick={() => set({ originalVolume: value.originalVolume === 0 ? 1 : 0 })}>
              {value.originalVolume === 0 ? "Unmute" : "Mute"}
            </Button>
          </div>
          <Slider
            min={0}
            max={150}
            step={5}
            value={[Math.round(value.originalVolume * 100)]}
            onValueChange={(v) => set({ originalVolume: (v[0] ?? 100) / 100 })}
            aria-label="Game audio volume"
          />
        </section>

        <div className="flex items-center justify-between gap-3 rounded-md border border-border px-3 py-2">
          <div>
            <Label htmlFor="normalize">Even out loudness</Label>
            <p className="text-xs text-muted-foreground">Brings the whole short to the level YouTube plays at, so quiet footage isn&apos;t quiet.</p>
          </div>
          <Switch id="normalize" checked={value.normalize} onCheckedChange={(c) => set({ normalize: c })} />
        </div>

        <section className="space-y-3 border-t border-border pt-5">
          <h3 className="flex items-center gap-2 text-sm font-medium"><MusicIcon className="size-4" aria-hidden /> Background music</h3>
          <div className="flex flex-wrap items-center gap-2">
            <Select value={music?.trackId ?? NO_MUSIC} onValueChange={chooseTrack}>
              <SelectTrigger className="w-full sm:w-72" aria-label="Music track"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value={NO_MUSIC}>No music</SelectItem>
                {tracks.map((t) => (
                  <SelectItem key={t.id} value={t.id}>{t.title} · {formatTimestamp(t.durationSeconds)}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            {!uploading ? (
              <Button type="button" size="sm" variant="outline" disabled={!persistence} onClick={() => setUploading(true)}>
                <PlusIcon data-icon="inline-start" /> Upload music
              </Button>
            ) : null}
            {track ? (
              <Button type="button" size="icon-sm" variant="ghost" aria-label={`Delete ${track.title}`} onClick={removeTrack}>
                <Trash2Icon />
              </Button>
            ) : null}
          </div>
          {uploading ? (
            <MusicUpload
              projectId={projectId}
              organizationId={organizationId}
              onCancel={() => setUploading(false)}
              onUploaded={(id) => {
                setUploading(false);
                toast.success("Music added.");
                set({ music: { trackId: id, startAt: 0, volume: music?.volume ?? 0.3, fadeOut: music?.fadeOut ?? true } });
                router.refresh();
              }}
            />
          ) : null}
          {music && !track ? (
            <p className="text-xs text-warning">This track is loading or was deleted. Pick another or choose No music.</p>
          ) : null}
          {music && track ? (
            <div className="space-y-4">
              <div className="space-y-3">
                <Label>Part of the song · {formatTimestamp(music.startAt)} → {formatTimestamp(musicEnd)}</Label>
                <Slider
                  min={0}
                  max={Math.max(0.1, startMax)}
                  step={0.1}
                  value={[Math.min(music.startAt, startMax)]}
                  onValueChange={(v) => setMusic({ startAt: Math.round((v[0] ?? 0) * 10) / 10 })}
                  aria-label="Where the music starts"
                />
                <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                  <span>Slide to choose which {Math.round(shortSeconds)} s of the {formatTimestamp(track.durationSeconds)} song plays.</span>
                  {track.url ? (
                    <Button type="button" size="sm" variant="secondary" onClick={listen}>
                      {listening ? <PauseIcon data-icon="inline-start" /> : <PlayIcon data-icon="inline-start" />}
                      {listening ? "Stop" : "Listen"}
                    </Button>
                  ) : null}
                </div>
                {track.url ? (
                  <audio
                    ref={listenRef}
                    src={track.url}
                    preload="metadata"
                    onTimeUpdate={(e) => {
                      if (e.currentTarget.currentTime >= music.startAt + shortSeconds) {
                        e.currentTarget.pause();
                        setListening(false);
                      }
                    }}
                    onPause={() => setListening(false)}
                    onEnded={() => setListening(false)}
                    className="hidden"
                  />
                ) : null}
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-3">
                  <Label>Music volume · {percent(music.volume)}</Label>
                  <Slider min={0} max={150} step={5} value={[Math.round(music.volume * 100)]} onValueChange={(v) => setMusic({ volume: (v[0] ?? 30) / 100 })} aria-label="Music volume" />
                </div>
                <div className="flex items-center justify-between gap-3 self-end rounded-md border border-border px-3 py-2">
                  <Label htmlFor="music-fade">Fade out at the end</Label>
                  <Switch id="music-fade" checked={music.fadeOut} onCheckedChange={(c) => setMusic({ fadeOut: c })} />
                </div>
              </div>
            </div>
          ) : null}
        </section>

        <section className="space-y-3 border-t border-border pt-5">
          <div className="flex items-center justify-between gap-3">
            <h3 className="flex items-center gap-2 text-sm font-medium"><MicIcon className="size-4" aria-hidden /> Voiceover</h3>
            <Switch checked={voice.enabled} onCheckedChange={(c) => setVoice({ enabled: c })} aria-label="Read the captions aloud" />
          </div>
          <p className="text-xs text-muted-foreground">
            A voice reads the captions you mark with <strong>Speak</strong> (in Caption text above), each when it appears on
            screen. Captions taken from the video&apos;s own speech are not spoken unless you mark them. The speech is made on
            your worker with open-source Piper, so there is no API key or cost. English voices only for now.
          </p>
          {voice.enabled && voicedCount === 0 ? (
            <p className="rounded-md bg-warning/10 px-3 py-2 text-sm text-warning">
              {captionCount === 0
                ? "The voice reads your captions, and this short has none yet. Use Add caption above to write what it should say."
                : "No caption is marked to be spoken yet. Click Speak on the lines the voice should read."}
            </p>
          ) : null}
          {voice.enabled && voicedCount > 0 ? (
            <p className="text-xs text-foreground">
              {voicedCount} of {captionCount} caption{captionCount === 1 ? "" : "s"} will be spoken.
            </p>
          ) : null}
          {voice.enabled ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="voice">Voice</Label>
                <Select value={voice.voice} onValueChange={(v) => setVoice({ voice: v as VoiceId })}>
                  <SelectTrigger id="voice" className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {VOICES.map((v) => (
                      <SelectItem key={v.id} value={v.id}>{v.label} · {v.accent}, {v.gender}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-3">
                <Label>Speed · {voice.speed.toFixed(2)}×</Label>
                <Slider min={70} max={150} step={5} value={[Math.round(voice.speed * 100)]} onValueChange={(v) => setVoice({ speed: (v[0] ?? 100) / 100 })} aria-label="Voice speed" />
              </div>
              <div className="space-y-3">
                <Label>Voice volume · {percent(voice.volume)}</Label>
                <Slider min={0} max={200} step={5} value={[Math.round(voice.volume * 100)]} onValueChange={(v) => setVoice({ volume: (v[0] ?? 100) / 100 })} aria-label="Voice volume" />
              </div>
              <div className="flex items-center justify-between gap-3 self-end rounded-md border border-border px-3 py-2">
                <Label htmlFor="voice-duck">Lower game audio and music while speaking</Label>
                <Switch id="voice-duck" checked={voice.duck} onCheckedChange={(c) => setVoice({ duck: c })} />
              </div>
              <p className="text-xs text-muted-foreground sm:col-span-2">
                To hear only the voice, mute the game audio above. A line too long for its caption is read a little faster
                (up to 35%), then cut. Give long lines more time with the caption&apos;s from and to boxes.
              </p>
            </div>
          ) : null}
        </section>
      </CardContent>
    </Card>
  );
}
