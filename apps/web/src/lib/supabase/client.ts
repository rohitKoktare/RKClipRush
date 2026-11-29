"use client";

import { createBrowserClient } from "@supabase/ssr";
import type { SupabaseClient } from "@supabase/supabase-js";

/**
 * Browser Supabase client. Uses only the publishable (anon) key; every query
 * is constrained by Row Level Security. Returns null in demo mode.
 */
export function createSupabaseBrowserClient(): SupabaseClient | null {
  // Referenced literally so Next.js inlines them into the client bundle.
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) return null;
  return createBrowserClient(url, key);
}
