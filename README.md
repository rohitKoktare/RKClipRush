# ClipRush AI

Turn long gaming livestreams into vertical Shorts. ClipRush finds the moments worth clipping (starting with GTA-style gameplay), ranks them, and produces 1080 × 1920 clips with animated captions.

> **Status: Milestone 1, Replay Intelligence prototype (v0.2).** YouTube metadata, Google OAuth channel connection and audience-retention analysis are implemented and tested against mocked Google APIs. They have **not yet been run against live Google or Supabase accounts**. Uploads, AI analysis, rendering and export are **not implemented yet**. Screens that show sample data say so with a "Sample data" banner. See [Implemented vs remaining](#implemented-vs-remaining).

## How it works

```
YouTube link ──► metadata (Data API v3)                      ┐
Own channel  ──► retention analytics (Analytics API, OAuth)  ├─► signals ─► scoring ─► review ─► clip render ─► captions ─► export
Uploaded file ─► frames / audio / transcript ─► AI detection ┘
```

ClipRush **never downloads video from YouTube**. A YouTube link provides metadata and, for the creator's own channel, retention analytics. Audiovisual analysis only runs on a file the creator uploads and attests they have the rights to.

## Repository layout

```
apps/
  web/                 Next.js 16 (App Router) dashboard, auth, route handlers
  worker/              Python 3.12 FastAPI service + Redis job runner (FFmpeg, analysis)
packages/
  shared-types/        Domain enums/types + scoring port + shared test vectors
  api-contracts/       Zod request/response schemas (web ⇄ worker, forms)
supabase/
  migrations/          Versioned SQL: schema, RLS, storage, caption presets
  tests/               Migration + RLS verification against a throwaway Postgres
  config.toml, seed.sql
docs/                  PRD, architecture, database, API, development guide, ADRs
docker-compose.yml     Redis + worker API + worker runner
```

## Quick start (demo mode, no accounts needed)

```bash
npm install
npm run dev            # http://localhost:3000
```

With no environment variables set, the app runs in **demo mode** on clearly labelled sample data. To connect Supabase, the worker and Redis, follow [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Checks

```bash
npm run check                                   # ESLint + tsc (strict) + Vitest, all workspaces
npm run build                                   # production build of the web app
cd apps/worker && .venv/Scripts/python -m pytest  # worker tests (Linux/macOS: .venv/bin/python)
```

Full command list, including linting the worker and verifying migrations, is in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#checks).

## Documentation

| Doc | What it covers |
|---|---|
| [docs/PRD.md](docs/PRD.md) | Product vision, users, scope, milestones |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, data flow, job lifecycle, security, risks, costs |
| [docs/DATABASE.md](docs/DATABASE.md) | Tables, ownership model, RLS and grants |
| [docs/API.md](docs/API.md) | Web routes, server actions, worker HTTP API, contracts |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Setup, environment variables, running everything locally, checks |
| [docs/decisions/](docs/decisions/) | Architecture decision records |

## Implemented vs remaining

**Working now**
- Dark dashboard shell with Dashboard, Projects, Import Video, Project Details, Highlight Results, Clip Editor, Generated Clips, Caption Templates and Settings.
- YouTube URL validation and video ID extraction with an official embed preview (no API calls).
- Supabase magic-link auth, session refresh in `proxy.ts`, and creating a project from the Import screen. These are written but **not yet tested against a live Supabase project**.
- A data access layer that reads Supabase under RLS when configured and falls back to labelled mock data otherwise.
- The database schema with RLS, column grants and storage policies, verified by 16 checks on Postgres.
- The worker API with health/readiness checks and authenticated enqueue/status endpoints.
- A reliable Redis job queue with leases, retries with backoff, dead-lettering, idempotency and temp-file cleanup, plus a `diagnostic` job.
- The highlight scoring engine in Python and TypeScript, tested against shared vectors.
- Retention-report parsing, ratio-to-timestamp conversion and spike detection (the groundwork for Replay Intelligence).
- An interactive clip editor: trimming to 15/30/45/60 s and caption styling with a live 9:16 preview. Edits are not saved yet.

**Milestone 1 (Replay Intelligence)**
- A YouTube Data API metadata job, started automatically when a project is created, with a manual refresh.
- Google OAuth channel connection (PKCE + state; the worker exchanges the code; refresh tokens are AES-256-GCM encrypted), plus disconnect with revocation.
- An own-channel retention job (YouTube Analytics API) that stores the curve, detects rewatched segments and writes the `audience_retention` and `replay_intensity` signals. Other creators' videos are marked unavailable, with the reason.
- **Public Video Discovery** for any public video: moments found from timestamps in public comments and chapters, clustered and ranked by how many different viewers mention them. Shown as unverified audience-interest candidates, never as proof the moment is exciting.
- Web → worker job dispatch, with reconciliation of jobs stuck in `queued`.
- A retention chart (hover/keyboard crosshair), a rewatched-segments table, and live job progress.

**Not implemented yet:** authorised uploads, FFmpeg processing, AI detection, transcription, scoring jobs, highlight review actions, clip rendering, caption burn-in, export, billing. See the milestone plan in [docs/PRD.md](docs/PRD.md#milestones).
