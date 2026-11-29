# ADR 0003: The web app dispatches jobs through the worker API, not Redis

**Status:** Accepted (2026-11-28)

**Context.** Next.js runs on Vercel (serverless). Talking to Redis directly would mean exposing Redis to the internet and duplicating the queue's key format in TypeScript.

**Decision.** The web app inserts a `processing_jobs` row (as the user, under RLS) and calls `POST /jobs` on the worker with a shared bearer secret. Only the worker knows the queue format.

**Consequences.** Redis stays private. A single HTTPS endpoint must be reachable from Vercel. If the dispatch call fails after the row insert, the row stays `queued`; a periodic reconciler (Milestone 1) re-dispatches stale queued rows, and the idempotency key makes that safe.
