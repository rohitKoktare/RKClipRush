import { z } from "zod";
import { CLIP_DURATIONS, RIGHTS_BASES } from "@cliprush/shared-types";
import { audioSettingsSchema } from "./audio";

/**
 * Clip, caption and source-video contracts. Mirrored on the worker by the
 * CaptionStyle model in apps/worker/app/captions/ass.py (camelCase on the wire).
 * Sizes are pixels at the 1080x1920 output, so the editor preview matches the render.
 */

export const CAPTION_POSITIONS = ["top", "middle", "bottom"] as const;
export const CAPTION_ANIMATIONS = ["none", "pop", "karaoke"] as const;
export const CROP_MODES = ["fill", "balanced", "fit"] as const;

const hexColor = z.string().regex(/^#[0-9A-Fa-f]{6}$/, "Use a #RRGGBB colour");

export const captionStyleSchema = z.object({
  fontFamily: z.string().min(1).max(60),
  fontSize: z.int().min(16).max(200),
  fontWeight: z.int().min(100).max(900),
  textColor: hexColor,
  highlightColor: hexColor,
  outlineColor: hexColor,
  outlineWidth: z.int().min(0).max(24),
  position: z.enum(CAPTION_POSITIONS),
  uppercase: z.boolean(),
  animation: z.enum(CAPTION_ANIMATIONS),
  maxWordsPerLine: z.int().min(1).max(10),
});
export type CaptionStyle = z.infer<typeof captionStyleSchema>;
export type CaptionPosition = CaptionStyle["position"];
export type CaptionAnimation = CaptionStyle["animation"];

/** fill: crop a 9:16 window out of the frame. fit: whole frame over a blurred copy. */
export const cropSchema = z.object({
  mode: z.enum(CROP_MODES),
  centerX: z.number().min(0).max(1),
});
export type Crop = z.infer<typeof cropSchema>;

const durationSchema = z.union(CLIP_DURATIONS.map((d) => z.literal(d)) as unknown as [z.ZodLiteral<15>, z.ZodLiteral<30>, z.ZodLiteral<45>, z.ZodLiteral<60>]);

/** Postgres allows a clip span of at most 61 s (keyframe tolerance over the 60 s target). */
export const MAX_CLIP_SPAN_SECONDS = 61;

export const updateClipRequestSchema = z
  .object({
    clipId: z.uuid(),
    title: z.string().trim().min(1, "Give the short a title").max(120),
    startSeconds: z.number().min(0),
    endSeconds: z.number().min(0),
    targetDuration: durationSchema,
    captionTemplateId: z.uuid().nullable(),
    captionStyle: captionStyleSchema,
    crop: cropSchema,
    audio: audioSettingsSchema,
  })
  .refine((v) => v.endSeconds > v.startSeconds, { message: "The end must be after the start", path: ["endSeconds"] })
  .refine((v) => v.endSeconds - v.startSeconds <= MAX_CLIP_SPAN_SECONDS, {
    message: "A short can be at most 60 seconds",
    path: ["endSeconds"],
  });
export type UpdateClipRequest = z.infer<typeof updateClipRequestSchema>;

export const createClipRequestSchema = z.object({
  projectId: z.uuid(),
  sourceVideoId: z.uuid(),
  startSeconds: z.number().min(0),
  /** Defaults to 30 s after the start. */
  endSeconds: z.number().min(0).optional(),
  candidateId: z.uuid().optional(),
  title: z.string().trim().min(1).max(120).optional(),
});
export type CreateClipRequest = z.infer<typeof createClipRequestSchema>;

export const captionWordSchema = z.object({
  word: z.string().min(1).max(60),
  start: z.number().min(0),
  end: z.number().min(0),
});
export const captionSegmentSchema = z
  .object({
    start: z.number().min(0),
    end: z.number().min(0),
    text: z.string().trim().min(1).max(500),
    words: z.array(captionWordSchema).max(200),
    /** Whether the voiceover speaks this line. */
    voiced: z.boolean().default(false),
  })
  .refine((s) => s.end > s.start, { message: "A caption must end after it starts" });
export type CaptionSegmentInput = z.infer<typeof captionSegmentSchema>;

export const saveCaptionsRequestSchema = z.object({
  clipId: z.uuid(),
  segments: z.array(captionSegmentSchema).max(200),
});
export type SaveCaptionsRequest = z.input<typeof saveCaptionsRequestSchema>;

export const SOURCE_MIME_TYPES = ["video/mp4", "video/quicktime", "video/x-matroska", "video/webm"] as const;

/** Registers an uploaded file. The user attests that they have the rights to it. */
export const registerSourceRequestSchema = z.object({
  projectId: z.uuid(),
  storagePath: z.string().min(1).max(500),
  originalFilename: z.string().min(1).max(255),
  mimeType: z.enum(SOURCE_MIME_TYPES),
  sizeBytes: z.int().min(1),
  rightsBasis: z.enum(RIGHTS_BASES),
  rightsConfirmed: z.literal(true, { error: "Confirm that you have the rights to this video" }),
});
export type RegisterSourceRequest = z.infer<typeof registerSourceRequestSchema>;

/** Saves a caption style as a reusable workspace template. */
export const saveCaptionTemplateRequestSchema = z.object({
  organizationId: z.uuid(),
  name: z.string().trim().min(1, "Give the template a name").max(80),
  style: captionStyleSchema,
});
export type SaveCaptionTemplateRequest = z.infer<typeof saveCaptionTemplateRequestSchema>;

/** A template key: lowercase letters, digits and dashes (unique per workspace). */
export function templateKey(name: string, suffix: string): string {
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 50) || "template";
  return `${slug}-${suffix.toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 8)}`;
}
