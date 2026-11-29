import { z } from "zod";
import { JOB_STATUSES, JOB_TYPES } from "@cliprush/shared-types";

/**
 * Contract for the web app -> worker dispatch call (POST {WORKER_API_URL}/jobs).
 * Mirrored by apps/worker/app/api/schemas.py (EnqueueJobRequest).
 */
export const enqueueJobRequestSchema = z.object({
  jobId: z.uuid(),
  type: z.enum(JOB_TYPES),
  /** Same key => same job; the worker will not enqueue it twice. */
  idempotencyKey: z.string().min(1).max(200),
  payload: z.record(z.string(), z.unknown()).default({}),
  maxAttempts: z.int().min(1).max(10).default(3),
});
export type EnqueueJobRequest = z.input<typeof enqueueJobRequestSchema>;

/** Mirrored by apps/worker/app/api/schemas.py (JobStatusResponse). */
export const jobStatusResponseSchema = z.object({
  jobId: z.uuid(),
  type: z.enum(JOB_TYPES),
  status: z.enum(JOB_STATUSES),
  progress: z.number().min(0).max(100),
  stage: z.string().nullable(),
  attempts: z.int().min(0),
  maxAttempts: z.int().min(1),
  errorCode: z.string().nullable(),
  errorMessage: z.string().nullable(),
});
export type JobStatusResponse = z.infer<typeof jobStatusResponseSchema>;

/** Job types a user may start from the UI. Pipeline-internal types are started by the worker. */
export const USER_STARTABLE_JOB_TYPES = [
  "metadata_fetch",
  "retention_fetch",
  "public_discovery",
  "media_extract",
  "caption_generate",
  "clip_render",
  "highlight_detect",
] as const;
export type UserStartableJobType = (typeof USER_STARTABLE_JOB_TYPES)[number];

export const startProjectJobRequestSchema = z.object({
  projectId: z.uuid(),
  type: z.enum(USER_STARTABLE_JOB_TYPES),
  /** Generated once per button render, so a double-click creates one job, not two. */
  requestId: z.uuid(),
  /** The source video (media_extract) or clip (caption_generate, clip_render) the job works on. */
  targetId: z.uuid().optional(),
  /** clip_render only: listen for speech and add captions first if the short has none. */
  autoCaptions: z.boolean().optional(),
});
export type StartProjectJobRequest = z.infer<typeof startProjectJobRequestSchema>;
