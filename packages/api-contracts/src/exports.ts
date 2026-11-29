import { z } from "zod";

/** Most shorts in one ZIP (each is roughly 10 to 60 MB). */
export const MAX_EXPORT_CLIPS = 50;

/** Download several rendered shorts as one ZIP (with SRT captions). */
export const createExportRequestSchema = z.object({
  clipIds: z.array(z.uuid()).min(1, "Choose at least one short").max(MAX_EXPORT_CLIPS, `At most ${MAX_EXPORT_CLIPS} shorts per ZIP`),
});
export type CreateExportRequest = z.infer<typeof createExportRequestSchema>;
