"use server";

import { createExportRequestSchema, type CreateExportRequest } from "@cliprush/api-contracts";
import { startJob } from "@/lib/jobs/start-job";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export type CreateExportResult = { ok: true; exportId: string; dispatched: boolean } | { ok: false; error: string };

interface ClipRow {
  id: string;
  organization_id: string;
  project_id: string;
  status: string;
}

/**
 * Starts a ZIP export of rendered shorts. RLS limits the shorts to the user's workspaces; all must
 * be in one workspace and rendered. The worker builds the ZIP (export_bundle).
 */
export async function createExport(input: CreateExportRequest): Promise<CreateExportResult> {
  const parsed = createExportRequestSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: parsed.error.issues[0]?.message ?? "Invalid request." };
  const clipIds = [...new Set(parsed.data.clipIds)];

  const supabase = await createSupabaseServerClient();
  if (!supabase) return { ok: false, error: "Exports need Supabase. Configure it first." };
  const { data: auth } = await supabase.auth.getUser();
  if (!auth.user) return { ok: false, error: "Your session has expired. Please sign in again." };

  const { data } = await supabase.from("clips").select("id, organization_id, project_id, status").in("id", clipIds);
  const clips = (data ?? []) as ClipRow[];
  if (clips.length !== clipIds.length) return { ok: false, error: "Some of those shorts no longer exist." };
  const orgs = new Set(clips.map((c) => c.organization_id));
  if (orgs.size !== 1) return { ok: false, error: "Choose shorts from one workspace." };
  if (clips.some((c) => c.status !== "rendered")) return { ok: false, error: "Render every chosen short first." };

  const organizationId = clips[0]!.organization_id;
  const projects = new Set(clips.map((c) => c.project_id));
  const { data: exported, error } = await supabase
    .from("exports")
    .insert({
      organization_id: organizationId,
      project_id: projects.size === 1 ? clips[0]!.project_id : null,
      requested_by: auth.user.id,
      kind: clips.length > 1 ? "batch_zip" : "single",
    })
    .select("id")
    .single();
  if (error || !exported) {
    console.error("createExport failed", error);
    return { ok: false, error: "Could not start the export." };
  }
  const exportId = (exported as { id: string }).id;
  // Keep the order the user chose; items are read back by created_at.
  for (const clipId of clipIds) {
    const { error: itemError } = await supabase
      .from("export_items")
      .insert({ organization_id: organizationId, export_id: exportId, clip_id: clipId });
    if (itemError) {
      console.error("createExport item failed", itemError);
      return { ok: false, error: "Could not start the export." };
    }
  }
  const started = await startJob(
    supabase,
    auth.user.id,
    { id: clips[0]!.project_id, organization_id: organizationId },
    "export_bundle",
    crypto.randomUUID(),
    { key: "exportId", id: exportId },
  );
  if (!started.ok) return started;
  return { ok: true, exportId, dispatched: started.dispatched };
}
