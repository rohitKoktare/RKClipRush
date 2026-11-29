import { z } from "zod";
import { youtubeVideoUrlSchema } from "./youtube";

/**
 * Body for creating a project from the Import Video screen.
 * `youtubeUrl` is transformed into a video ID by the schema.
 *
 * Creating a project only records the link. Rights attestation happens when an
 * authorised source file is uploaded (source_videos.rights_attested_at), because
 * a public YouTube link never implies permission to download or analyse it.
 */
export const createProjectRequestSchema = z.object({
  title: z.string().trim().min(1, "Give the project a name").max(120),
  youtubeUrl: youtubeVideoUrlSchema,
});

/** Form input type (before transform) and parsed output type. */
export type CreateProjectInput = z.input<typeof createProjectRequestSchema>;
export type CreateProjectRequest = z.output<typeof createProjectRequestSchema>;
