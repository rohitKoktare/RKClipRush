import { connection } from "next/server";
import { checkHealth } from "@/lib/health";

/** Liveness/readiness for the web app and its integrations. Public; contains no secrets. */
export async function GET() {
  await connection(); // always evaluate at request time
  const health = await checkHealth();
  // 200 even when degraded: the web app itself is up. Inspect `components` for details.
  return Response.json(health, { headers: { "Cache-Control": "no-store" } });
}
