"use server";

import { z } from "zod";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import { disconnectYouTube, WorkerError } from "@/lib/worker-client";

export type DisconnectResult = { ok: true } | { ok: false; error: string };

/**
 * Disconnects a YouTube channel: the worker revokes the grant at Google and
 * deletes the stored token. Retention data already fetched is kept.
 */
export async function disconnectYouTubeChannel(connectionId: string): Promise<DisconnectResult> {
  if (!z.uuid().safeParse(connectionId).success) return { ok: false, error: "Invalid connection." };

  const supabase = await createSupabaseServerClient();
  if (!supabase) return { ok: false, error: "Supabase is not configured." };
  const { data: userData } = await supabase.auth.getUser();
  if (!userData.user) return { ok: false, error: "Your session has expired. Please sign in again." };

  // RLS: visible only to members of the connection's organization.
  const { data: connection } = await supabase
    .from("youtube_connections")
    .select("id, organization_id")
    .eq("id", connectionId)
    .maybeSingle();
  if (!connection) return { ok: false, error: "Connection not found." };

  try {
    await disconnectYouTube(connectionId, (connection as { organization_id: string }).organization_id);
    return { ok: true };
  } catch (e) {
    console.error("disconnect failed", e);
    return {
      ok: false,
      error: e instanceof WorkerError && e.status === null ? "The worker is unreachable." : "Could not disconnect.",
    };
  }
}
