import "server-only";

import { z } from "zod";
import { EXPORT_STATUSES } from "@cliprush/shared-types";
import { signedStorageUrl } from "@/lib/data/clips";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export interface ExportSummary {
  id: string;
  status: (typeof EXPORT_STATUSES)[number];
  clipCount: number;
  sizeBytes: number | null;
  createdAt: string;
  expiresAt: string | null;
  errorMessage: string | null;
  /** Short-lived signed download URL while the ZIP exists. */
  downloadUrl: string | null;
}

const num = z.union([z.number(), z.string()]).transform(Number);
const rowSchema = z.object({
  id: z.string(),
  status: z.enum(EXPORT_STATUSES),
  size_bytes: num.nullable(),
  created_at: z.string(),
  expires_at: z.string().nullable(),
  error_message: z.string().nullable(),
  storage_path: z.string().nullable(),
  export_items: z.array(z.object({ count: z.number() })).catch([]),
});

/** The user's recent exports, newest first, with download links for ready ones. */
export async function listExports(): Promise<ExportSummary[]> {
  const now = Date.now();
  const supabase = await createSupabaseServerClient();
  if (!supabase) return [];
  const { data, error } = await supabase
    .from("exports")
    .select("id, status, size_bytes, created_at, expires_at, error_message, storage_path, export_items(count)")
    .order("created_at", { ascending: false })
    .limit(10);
  if (error) throw new Error(`Failed to load exports: ${error.message}`);
  const rows = (data ?? []).map((raw) => rowSchema.parse(raw));
  return Promise.all(
    rows.map(async (r) => {
      const expired = r.status === "expired" || (r.expires_at !== null && Date.parse(r.expires_at) < now);
      const day = r.created_at.slice(0, 10);
      const downloadUrl =
        r.status === "ready" && !expired
          ? await signedStorageUrl("exports", r.storage_path, 3600, `cliprush-shorts-${day}.zip`)
          : null;
      return {
        id: r.id,
        status: expired && r.status === "ready" ? "expired" : r.status,
        clipCount: r.export_items[0]?.count ?? 0,
        sizeBytes: r.size_bytes,
        createdAt: r.created_at,
        expiresAt: r.expires_at,
        errorMessage: r.error_message,
        downloadUrl,
      };
    }),
  );
}
