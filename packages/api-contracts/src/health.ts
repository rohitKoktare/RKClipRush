import { z } from "zod";

export const componentHealthSchema = z.object({
  status: z.enum(["ok", "unconfigured", "down"]),
  detail: z.string().optional(),
});
export type ComponentHealth = z.infer<typeof componentHealthSchema>;

/** Response of the web app's GET /api/health. Never contains secrets. */
export const webHealthResponseSchema = z.object({
  status: z.enum(["ok", "degraded"]),
  version: z.string(),
  components: z.object({
    supabase: componentHealthSchema,
    worker: componentHealthSchema,
    youtubeDataApi: componentHealthSchema,
    googleOAuth: componentHealthSchema,
  }),
});
export type WebHealthResponse = z.infer<typeof webHealthResponseSchema>;
