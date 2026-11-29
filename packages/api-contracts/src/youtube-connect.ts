import { z } from "zod";

/**
 * Web app -> worker: finish the Google OAuth flow.
 * Mirrored by apps/worker/app/api/schemas.py (ConnectYouTubeRequest/Response).
 */
export const connectYouTubeRequestSchema = z.object({
  code: z.string().min(1).max(2048),
  codeVerifier: z.string().min(43).max(128),
  redirectUri: z.url(),
  organizationId: z.uuid(),
  userId: z.uuid(),
});
export type ConnectYouTubeRequest = z.infer<typeof connectYouTubeRequestSchema>;

export const connectYouTubeResponseSchema = z.object({
  connectionId: z.uuid(),
  channelId: z.string(),
  channelTitle: z.string(),
  linkedProjects: z.int().min(0),
});
export type ConnectYouTubeResponse = z.infer<typeof connectYouTubeResponseSchema>;
