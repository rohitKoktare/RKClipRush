"use client";

import { useState, useTransition } from "react";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { CheckCircle2Icon, Loader2Icon, YoutubeIcon } from "lucide-react";
import { toast } from "sonner";
import {
  createProjectRequestSchema,
  parseYouTubeVideoId,
  type CreateProjectInput,
  type CreateProjectRequest,
} from "@cliprush/api-contracts";
import { YouTubeEmbed } from "@/components/youtube-embed";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { createProject } from "./actions";

export function ImportVideoForm({ persistenceEnabled }: { persistenceEnabled: boolean }) {
  const [isPending, startTransition] = useTransition();
  const [serverError, setServerError] = useState<string | null>(null);

  const form = useForm<CreateProjectInput, unknown, CreateProjectRequest>({
    resolver: zodResolver(createProjectRequestSchema),
    defaultValues: { title: "", youtubeUrl: "" },
    mode: "onTouched",
  });
  const { errors } = form.formState;

  const urlValue = useWatch({ control: form.control, name: "youtubeUrl" });
  const videoId = urlValue ? parseYouTubeVideoId(urlValue) : null;

  const onSubmit = form.handleSubmit((values) => {
    setServerError(null);
    startTransition(async () => {
      // Send the raw input; the server action re-validates with the same schema.
      const result = await createProject({ title: values.title, youtubeUrl: form.getValues("youtubeUrl") });
      // On success the action redirects, so only failures return here.
      if (result && !result.ok) {
        setServerError(result.error);
        for (const [field, messages] of Object.entries(result.fieldErrors ?? {})) {
          if (messages?.[0]) form.setError(field as keyof CreateProjectInput, { message: messages[0] });
        }
        toast.error(result.error);
      }
    });
  });

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-6">
      <div className="space-y-2">
        <Label htmlFor="youtubeUrl">YouTube video link</Label>
        <div className="relative">
          <YoutubeIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input
            id="youtubeUrl"
            placeholder="https://www.youtube.com/watch?v=…"
            autoComplete="off"
            className="pl-9"
            aria-invalid={errors.youtubeUrl ? true : undefined}
            aria-describedby="youtubeUrl-hint"
            {...form.register("youtubeUrl")}
          />
        </div>
        {errors.youtubeUrl ? (
          <p className="text-sm text-destructive">{errors.youtubeUrl.message}</p>
        ) : videoId ? (
          <p id="youtubeUrl-hint" className="flex items-center gap-1.5 text-sm text-success">
            <CheckCircle2Icon className="size-3.5" aria-hidden /> Video ID <code className="font-mono">{videoId}</code>
          </p>
        ) : (
          <p id="youtubeUrl-hint" className="text-sm text-muted-foreground">
            Watch, youtu.be, Shorts and live links are supported.
          </p>
        )}
      </div>

      {videoId ? <YouTubeEmbed videoId={videoId} title="Preview of the linked YouTube video" /> : null}

      <div className="space-y-2">
        <Label htmlFor="title">Project name</Label>
        <Input
          id="title"
          placeholder="GTA 6 heist stream, part 1"
          aria-invalid={errors.title ? true : undefined}
          {...form.register("title")}
        />
        {errors.title ? <p className="text-sm text-destructive">{errors.title.message}</p> : null}
      </div>

      {serverError ? (
        <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {serverError}
        </p>
      ) : null}

      <div className="flex items-center gap-3">
        <Button type="submit" disabled={isPending || !persistenceEnabled}>
          {isPending ? <Loader2Icon className="animate-spin" data-icon="inline-start" /> : null}
          Create project
        </Button>
        {!persistenceEnabled ? (
          <span className="text-sm text-muted-foreground">
            Saving is disabled in demo mode. Link validation and preview still work.
          </span>
        ) : null}
      </div>
    </form>
  );
}
