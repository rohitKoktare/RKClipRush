# Development guide

## Prerequisites

| Tool | Version | Needed for |
|---|---|---|
| Node.js | ≥ 20.9 (tested on 26) | Web app, packages |
| npm | ≥ 10 | Workspaces |
| Python | 3.12+ | Worker, migration verification |
| Docker Desktop | recent | Redis, worker containers, local Supabase |
| Supabase CLI | recent (`npx supabase`) | Local Supabase stack, migrations |
| FFmpeg | 6+ | Only when running the worker outside Docker (the image installs it) |

**Windows + Docker Desktop:** a terminal opened before Docker was installed will not find `docker`. Open a new terminal (or restart VS Code). Docker Desktop must be running (whale icon in the tray) before `docker compose` or `npx supabase start`.

Commands below use Windows paths for the Python venv (`.venv\Scripts\...`). On macOS/Linux, use `.venv/bin/...`.

## 1. Web app only (demo mode)

```bash
npm install
npm run dev                # http://localhost:3000
```

Without environment variables the app shows labelled sample data, and saving projects is disabled.

## 2. Supabase (database + auth)

Local stack (requires Docker):

```bash
npx supabase start         # prints API URL, publishable/anon key, secret/service_role key
npx supabase db reset      # applies supabase/migrations + seed.sql
```

Then create `apps/web/.env.local` from `apps/web/.env.example`:

```dotenv
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=<publishable or anon key>
NEXT_PUBLIC_SITE_URL=http://localhost:3000
```

Restart `npm run dev`, open `/login` and request a magic link. Local emails are captured by Mailpit at http://127.0.0.1:54324. Signing up creates your personal workspace automatically.

Hosted project: link it with `npx supabase link --project-ref <ref>`, push migrations with `npx supabase db push`, and add `http://localhost:3000/auth/callback` (and your production URL) to Auth → URL Configuration → Redirect URLs.

## 3. Redis + worker

### Option A: everything in Docker

```bash
cp .env.example .env       # set WORKER_API_SECRET (and optionally SUPABASE_URL / SUPABASE_SECRET_KEY)
docker compose up -d --build
curl http://localhost:8000/ready
```

### Option B: Redis in Docker, worker from a venv (best for development)

```bash
docker compose up -d redis

cd apps/worker
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
copy .env.example .env     # set WORKER_API_SECRET
.venv\Scripts\uvicorn app.api.main:app_factory --factory --reload --port 8000   # terminal 1
.venv\Scripts\python -m app.runner                                              # terminal 2
```

Smoke test (PowerShell; replace the secret):

```powershell
$h = @{ Authorization = "Bearer <WORKER_API_SECRET>" }
$id = [guid]::NewGuid().ToString()
Invoke-RestMethod -Method Post http://localhost:8000/jobs -Headers $h -ContentType application/json `
  -Body (@{ jobId = $id; type = "diagnostic"; idempotencyKey = "smoke-$id" } | ConvertTo-Json)
Invoke-RestMethod http://localhost:8000/jobs/$id -Headers $h      # status: succeeded
```

Point the web app at the worker in `apps/web/.env.local`:

```dotenv
WORKER_API_URL=http://localhost:8000
WORKER_API_SECRET=<same secret>
```

Settings → Integrations and `GET /api/health` then show the worker as connected.

## 4. YouTube + Google (Replay Intelligence)

You need one Google Cloud project (free) with two credentials.

1. **Enable APIs** (APIs & Services → Library): *YouTube Data API v3* and *YouTube Analytics API*.
2. **API key** (Credentials → Create credentials → API key). Restrict it to *YouTube Data API v3*. Put it in the worker's `YOUTUBE_API_KEY`.
3. **OAuth consent screen**: User type *External*; add the scopes `youtube.readonly` and `yt-analytics.readonly`; add your own Google account as a **test user**. While the app is in *Testing*, only test users can connect (up to 100), and refresh tokens expire after 7 days, so you will need to reconnect weekly until the app is verified.
4. **OAuth client** (Credentials → OAuth client ID → *Web application*):
   - Authorised redirect URI: `http://localhost:3000/api/youtube/callback` (plus your production URL later).
   - Put the **client id** in both `apps/web/.env.local` and the worker env (`GOOGLE_OAUTH_CLIENT_ID`).
   - Put the **client secret** only in the worker env (`GOOGLE_OAUTH_CLIENT_SECRET`).
5. **Encryption key** for stored refresh tokens, worker only:
   `python -c "import base64, os; print(base64.b64encode(os.urandom(32)).decode())"` → `TOKEN_ENCRYPTION_KEY`.
6. The worker also needs `SUPABASE_URL` and `SUPABASE_SECRET_KEY` (service role) to store results.

Then, with web, worker API, runner, Redis and Supabase running:

1. Settings → **Connect YouTube channel** → approve both permissions.
2. Import Video → paste a link to one of **your own** videos. Metadata is fetched automatically, and the project is linked to your channel.
3. Project page → **Fetch retention**. The chart and rewatched segments appear when the job finishes (the page refreshes itself while jobs run).

Retention needs a video that has been public for about 48 hours with enough views; otherwise the signal is stored as *unavailable* with that reason.

## 5. Making shorts (FFmpeg, captions, uploads)

1. **FFmpeg** (includes FFprobe). Windows: `winget install Gyan.FFmpeg`. macOS: `brew install ffmpeg`. Linux: `apt install ffmpeg`. Open a **new** terminal afterwards. If the worker still reports it missing (`GET :8000/ready`), set `FFMPEG_PATH` and `FFPROBE_PATH` in `apps/worker/.env`.
2. **Speech recognition:** `cd apps/worker && .venv\Scripts\pip install -e ".[dev,transcribe,voice]"`. The first caption job downloads the Whisper model (about 145 MB for `base`) from Hugging Face, then it works offline. `voice` adds Piper for voiceovers; each voice (about 60 MB) downloads on first use.
3. **Caption font:** the render uses libass. On Windows, copy a bold font into a folder (for example `apps/worker/.fonts/`, git-ignored) and set `CAPTION_FONTS_DIR` to it. The Docker image installs Inter instead.
4. **Storage limits:** local Supabase accepts large files (`supabase/config.toml` sets 50 GiB). Hosted Free caps uploads at 50 MB.
5. Restart the worker API and runner after changing `.env`.

Then: project → Overview → upload a video (tick the rights box) → wait for **Ready** → Highlights → **Create short** on any moment → editor → **Generate captions** → adjust → **Render short** → **Download MP4**.

## Environment variables

### apps/web (`apps/web/.env.local`)

| Variable | Scope | Required | Purpose |
|---|---|---|---|
| `NEXT_PUBLIC_SUPABASE_URL` | public | for real data | Supabase API URL |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | public | for real data | Publishable (or legacy anon) key; safe in the browser because of RLS |
| `NEXT_PUBLIC_SITE_URL` | public | no (default `http://localhost:3000`) | Base URL for auth redirects |
| `WORKER_API_URL` | server | for jobs | Worker base URL |
| `WORKER_API_SECRET` | server | for jobs | Bearer secret shared with the worker (≥ 32 chars) |
| `GOOGLE_OAUTH_CLIENT_ID` | server | for channel connection | OAuth client id (the secret lives on the worker) |

### apps/worker (`apps/worker/.env`, or the root `.env` for Docker Compose)

| Variable | Default | Purpose |
|---|---|---|
| `REDIS_URL` | `redis://localhost:6379/0` | Queue connection |
| `REDIS_KEY_PREFIX` | `cliprush` | Key namespace |
| `WORKER_API_SECRET` | — (required for the API) | Bearer secret, ≥ 32 chars |
| `SUPABASE_URL` / `SUPABASE_SECRET_KEY` | unset | Mirror job status into `processing_jobs`. Service-role key: bypasses RLS, worker only. |
| `WORKER_TEMP_DIR` | `<system temp>/cliprush` | Per-job scratch space |
| `WORKER_TEMP_MAX_AGE_HOURS` | `6` | Stale scratch dirs deleted at start-up |
| `WORKER_LEASE_SECONDS` | `300` | Visibility timeout before a crashed job is retried |
| `WORKER_RETRY_BASE_SECONDS` / `_MAX_SECONDS` | `10` / `600` | Exponential backoff |
| `WORKER_POLL_TIMEOUT_SECONDS` | `5` | Blocking wait for new jobs |
| `FFMPEG_PATH` / `FFPROBE_PATH` | found on PATH | FFmpeg binaries, if not on PATH |
| `CAPTION_FONTS_DIR` | unset | Folder of TTF/OTF fonts for burned-in captions |
| `WHISPER_MODEL` | `base` | faster-whisper model size (`tiny`, `base`, `small`, `medium`) |
| `WHISPER_LANGUAGE` | auto-detect | Force the spoken language, for example `en` or `hi` |
| `SOURCE_CACHE_DIR` | `<system temp>/cliprush-sources` | Where uploaded sources are cached for fast clip jobs |
| `SOURCE_CACHE_MAX_GB` | `30` | Cache size limit; least recently used files are evicted |
| `RENDER_PRESET` | `veryfast` | x264 preset. Slower presets make smaller files at the same quality, not sharper ones |
| `RENDER_CRF` | `17` | Quality (12 to 28; lower is better and bigger) |
| `SCRIPT_PROVIDER` | `none` | AI voiceover scripts: `anthropic` (paid, needs `ANTHROPIC_API_KEY`), `ollama` (free, local) or `none` |
| `ANTHROPIC_API_KEY` | unset | Only for `SCRIPT_PROVIDER=anthropic`. Keep it in `.env`, never in git |
| `SCRIPT_MODEL` / `SCRIPT_EFFORT` | `claude-opus-5-5` / `low` | Claude model and effort for scripts (see ADR 0014 for cost) |
| `OLLAMA_URL` / `OLLAMA_MODEL` | `http://127.0.0.1:11434` / `llama3.2` | Local model for `SCRIPT_PROVIDER=ollama` |
| `SCRIPT_DAILY_LIMIT` | `50` | Paid scripts per workspace per day |
| `VOICES_DIR` | `<system temp>/cliprush-voices` | Where Piper voices are downloaded (Docker: `/models/piper`) |
| `WORKER_RECONCILE_INTERVAL_SECONDS` | `30` | Re-enqueue `processing_jobs` rows stuck in `queued` |
| `YOUTUBE_API_KEY` | unset | YouTube Data API v3 key (metadata) |
| `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` | unset | Channel connection, token refresh |
| `TOKEN_ENCRYPTION_KEY` | unset | base64 32-byte AES-256-GCM key for refresh tokens. Changing it forces users to reconnect. |
| `RETENTION_AUDIENCE_TYPE` | `ORGANIC` | Audience type for retention reports |
| `DISCOVERY_MAX_COMMENT_PAGES` | `10` | Comment pages read per discovery run (100 comments and 1 quota unit each) |
| `DISCOVERY_WINDOW_SECONDS` | `30` | Timestamps within this window count as the same moment |
| `LOG_LEVEL` | `INFO` | JSON logs to stdout |

Generate a secret: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.

**Never commit `.env` files.** Only `*.env.example` templates are tracked. The service-role key, the Google client secret and `TOKEN_ENCRYPTION_KEY` must never appear in `apps/web` or in any `NEXT_PUBLIC_` variable.

## Checks

| What | Command (repo root unless noted) |
|---|---|
| Lint + typecheck + tests (all TS workspaces) | `npm run check` |
| Production build | `npm run build` |
| Worker tests | `cd apps/worker && .venv\Scripts\python -m pytest` |
| Worker lint/format | `cd apps/worker && .venv\Scripts\ruff check . && .venv\Scripts\ruff format --check .` |
| Worker types | `cd apps/worker && .venv\Scripts\mypy` |
| Worker tests that run real FFmpeg | set `CLIPRUSH_TEST_FFMPEG` / `CLIPRUSH_TEST_FFPROBE` to the binaries if they are not on PATH; the tests skip when FFmpeg is absent |
| Migrations + RLS on Postgres (no Docker) | `python -m venv .venv-db && .venv-db\Scripts\pip install -r supabase/tests/requirements.txt && .venv-db\Scripts\python supabase/tests/verify_migrations.py` |
| Migrations on the real Supabase stack | `npx supabase db reset` |

Current baseline: 177 TS tests, 306 Python tests (with FFmpeg installed; some skip without it, and the real-voice test needs `CLIPRUSH_TEST_VOICES_DIR`), 17 migration checks (including per-caption voiceover), clean ESLint/tsc/ruff/mypy (strict).

## Conventions

- **TypeScript strict** everywhere (`noUncheckedIndexedAccess` in the packages).
- **Validate at boundaries** with Zod (web) and Pydantic (worker); reuse the schemas in `packages/api-contracts`.
- **Next 16 + Cache Components:** anything that reads cookies, `params`, `searchParams` or `usePathname` goes inside `<Suspense>`. `next build` fails otherwise. Middleware is `src/proxy.ts`. Read `node_modules/next/dist/docs/` before using unfamiliar APIs (see `apps/web/AGENTS.md`).
- **Mock data** lives only in `apps/web/src/lib/mock/`, is returned only by `src/lib/data/*` in demo mode, and is always shown under the sample-data banner.
- **Worker handlers** must be idempotent (at-least-once delivery), raise `RetryableJobError` or `PermanentJobError`, report progress through `ctx.progress()`, and write files only inside `ctx.work_dir`.
- **Enums** change in three places (TS, Python, SQL migration); the contract-sync test enforces it.
- **Schema changes** go in new migrations only.
- **No paid services** without documenting the cost in ARCHITECTURE.md.
- **Server → client props:** never pass a component or function (for example a Lucide icon component) from a Server Component to a Client Component; pass a rendered element (`icon={<Icon />}`). The build does not catch this; it fails at render time.
- **Verify UI in a browser**, not only with `curl`: client-side errors only show after hydration. Headless Edge/Chrome works: `msedge --headless=new --dump-dom <url>` or `--screenshot`.

## Adding a job type (example: `metadata_fetch`)

1. Write the handler in `apps/worker/app/jobs/` and register it in `HANDLERS`.
2. Write tests with fakeredis and `httpx.MockTransport` (no live API calls in tests).
3. In the web app: insert the `processing_jobs` row as the user, then call `POST /jobs` with the same `jobId` and a deterministic `idempotencyKey`.
4. Show progress from `processing_jobs` in the UI.
