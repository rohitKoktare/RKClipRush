import { z } from "zod";

/**
 * Environment configuration.
 *
 * Every integration is optional at this stage so the app boots for UI work
 * without any accounts. Each helper returns `null` when its integration is
 * not configured, and callers must handle that explicitly (no silent fakes).
 *
 * NEXT_PUBLIC_* values are inlined into the browser bundle at build time and
 * must be referenced literally (process.env.NEXT_PUBLIC_X), not dynamically.
 */

const emptyToUndefined = (value: unknown) =>
  typeof value === "string" && value.trim() === "" ? undefined : value;

const optionalUrl = z.preprocess(emptyToUndefined, z.url().optional());
const optionalString = z.preprocess(emptyToUndefined, z.string().min(1).optional());

const publicEnvSchema = z.object({
  NEXT_PUBLIC_SUPABASE_URL: optionalUrl,
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: optionalString,
  NEXT_PUBLIC_SITE_URL: z.preprocess(emptyToUndefined, z.url().default("http://localhost:3000")),
});

const serverEnvSchema = z.object({
  WORKER_API_URL: optionalUrl,
  WORKER_API_SECRET: z.preprocess(emptyToUndefined, z.string().min(32).optional()),
  // Public OAuth client id; the client secret lives only in the worker.
  GOOGLE_OAUTH_CLIENT_ID: optionalString,
});

export type PublicEnv = z.infer<typeof publicEnvSchema>;
export type ServerEnv = z.infer<typeof serverEnvSchema>;

function formatIssues(error: z.ZodError): string {
  return error.issues.map((i) => `${i.path.join(".")}: ${i.message}`).join("; ");
}

export function getPublicEnv(): PublicEnv {
  const parsed = publicEnvSchema.safeParse({
    NEXT_PUBLIC_SUPABASE_URL: process.env.NEXT_PUBLIC_SUPABASE_URL,
    NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY,
    NEXT_PUBLIC_SITE_URL: process.env.NEXT_PUBLIC_SITE_URL,
  });
  if (!parsed.success) {
    throw new Error(`Invalid public environment variables: ${formatIssues(parsed.error)}`);
  }
  return parsed.data;
}

/** Server-only. Do not call from Client Components. */
export function getServerEnv(): ServerEnv {
  const parsed = serverEnvSchema.safeParse({
    WORKER_API_URL: process.env.WORKER_API_URL,
    WORKER_API_SECRET: process.env.WORKER_API_SECRET,
    GOOGLE_OAUTH_CLIENT_ID: process.env.GOOGLE_OAUTH_CLIENT_ID,
  });
  if (!parsed.success) {
    throw new Error(`Invalid server environment variables: ${formatIssues(parsed.error)}`);
  }
  return parsed.data;
}

export interface SupabasePublicConfig {
  url: string;
  publishableKey: string;
}

/** Returns null when Supabase is not configured (the app then runs in demo mode). */
export function getSupabaseConfig(): SupabasePublicConfig | null {
  const env = getPublicEnv();
  if (!env.NEXT_PUBLIC_SUPABASE_URL || !env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY) return null;
  return { url: env.NEXT_PUBLIC_SUPABASE_URL, publishableKey: env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY };
}

export interface WorkerConfig {
  url: string;
  secret: string;
}

export function getGoogleOAuthClientId(): string | null {
  return getServerEnv().GOOGLE_OAUTH_CLIENT_ID ?? null;
}

/** Where Google sends the user back after consent. Must be registered in Google Cloud. */
export function getYouTubeRedirectUri(): string {
  return new URL("/api/youtube/callback", getPublicEnv().NEXT_PUBLIC_SITE_URL).toString();
}

export function getWorkerConfig(): WorkerConfig | null {
  const env = getServerEnv();
  if (!env.WORKER_API_URL || !env.WORKER_API_SECRET) return null;
  return { url: env.WORKER_API_URL.replace(/\/+$/, ""), secret: env.WORKER_API_SECRET };
}
