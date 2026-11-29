"use server";

import { z } from "zod";
import {
  saveCaptionTemplateRequestSchema,
  templateKey,
  type SaveCaptionTemplateRequest,
} from "@cliprush/api-contracts";
import { createSupabaseServerClient } from "@/lib/supabase/server";

type Result<T = object> = ({ ok: true } & T) | { ok: false; error: string };

async function signedIn() {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return null;
  const { data } = await supabase.auth.getUser();
  return data.user ? supabase : null;
}

/** Saves a caption style as a workspace template (RLS: members of that workspace only). */
export async function saveCaptionTemplate(input: SaveCaptionTemplateRequest): Promise<Result<{ templateId: string }>> {
  const parsed = saveCaptionTemplateRequestSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: parsed.error.issues[0]?.message ?? "Invalid template." };
  const supabase = await signedIn();
  if (!supabase) return { ok: false, error: "Your session has expired. Please sign in again." };
  const { organizationId, name, style } = parsed.data;
  const { data, error } = await supabase
    .from("caption_templates")
    .insert({
      organization_id: organizationId,
      key: templateKey(name, crypto.randomUUID().slice(0, 6)),
      name,
      style,
    })
    .select("id")
    .single();
  if (error || !data) {
    console.error("saveCaptionTemplate failed", error);
    return { ok: false, error: "Could not save the template." };
  }
  return { ok: true, templateId: (data as { id: string }).id };
}

/** Deletes a workspace template. Shorts that used it keep their style (it is saved on each short). */
export async function deleteCaptionTemplate(templateId: string): Promise<Result> {
  if (!z.uuid().safeParse(templateId).success) return { ok: false, error: "Invalid request." };
  const supabase = await signedIn();
  if (!supabase) return { ok: false, error: "Your session has expired. Please sign in again." };
  // RLS only allows deleting the workspace's own templates, never the system presets.
  const { data, error } = await supabase.from("caption_templates").delete().eq("id", templateId).select("id");
  if (error) {
    console.error("deleteCaptionTemplate failed", error);
    return { ok: false, error: "Could not delete the template." };
  }
  if (!data || data.length === 0) return { ok: false, error: "Template not found." };
  return { ok: true };
}
