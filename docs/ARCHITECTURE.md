# Architecture

## Overview

```
                ┌──────────────────────────── Vercel ────────────────────────────┐
 Browser ──────►│ Next.js 16 (apps/web)                                           │
   │            │  • proxy.ts: Supabase session refresh, auth redirect            │
   │            │  • Server Components / Server Actions / Route Handlers          │
   │            │  • Data access layer (lib/data): RLS-scoped Supabase queries    │
   │            └───────┬───────────────────────────────┬─────────────────────────┘
   │ publishable key    │ user JWT (RLS)                │ HTTPS + Bearer WORKER_API_SECRET
   ▼                    ▼                               ▼
┌──────────────── Supabase ───────────────┐   ┌──────── Worker host (Docker) ────────┐
│ Auth (magic link, later Google OAuth)   │   │ worker-api   FastAPI  /health /ready │
│ Postgres + RLS (source of truth)        │◄──│              POST /jobs, GET /jobs/id│
│ Storage: source-videos, clip-renders,   │   │ worker-runner  python -m app.runner  │
│          exports (private buckets)      │◄──│   FFmpeg, analysis, scoring          │
└─────────────────────────────────────────┘   │ redis        queue (AOF on)          │
     ▲  service-role key (worker only)        └──────────────────────────────────────┘
     └────────────────────────────────────────────────┘
```

There are three deployables: the web app (Vercel), Supabase (hosted), and one worker image run as two processes next to Redis. There are no microservices beyond that.

## Components

### apps/web (Next.js 16, App Router)

- **Cache Components** is enabled, so request-time reads (cookies, `params`, `usePathname`) must sit inside `<Suspense>`. Static parts of each page prerender into the shell; session-dependent data streams in. The build enforces this.
- `src/proxy.ts` (Next 16's replacement for `middleware.ts`) refreshes the Supabase session on every request and redirects signed-out users to `/login`. In demo mode it does nothing.
- `src/lib/env.ts`: Zod-validated environment. Each integration is optional and its getter returns `null` when unconfigured.
- `src/lib/supabase/`: browser, server and proxy clients from `@supabase/ssr`. The web app only ever uses the **publishable key**; every query runs as the signed-in user under RLS.
- `src/lib/data/`: the data access layer. With Supabase configured it queries real tables; without it, it returns mock data tagged `source: "mock"`, and pages show the sample-data banner. The two are never mixed.
- `src/lib/mock/`: the only place sample data lives.
- UI: Tailwind CSS 4, shadcn/ui (Radix, "nova" preset), a dark-only theme with violet primary tokens in `globals.css`.

### apps/worker (Python 3.12)

One image runs two processes:

| Process | Command | Role |
|---|---|---|
| `worker-api` | `uvicorn app.api.main:app_factory --factory` | Health/readiness checks; accepts jobs from the web app |
| `worker-runner` | `python -m app.runner` | Claims jobs from Redis, runs handlers, reports progress |

| Module | Responsibility |
|---|---|
| `app/queue/redis_queue.py` | Reliable queue (see [Job lifecycle](#job-lifecycle)) |
| `app/runner.py` | Claim → run handler in a temp dir → complete/fail; heartbeats; graceful SIGTERM |
| `app/jobs/` | Handler registry (only `diagnostic` so far), job context, error types |
| `app/status/supabase_sink.py` | Mirrors job state into `processing_jobs` through PostgREST with the service-role key |
| `app/scoring/engine.py` | Highlight scoring, the source of truth |
| `app/replay/retention.py` | Analytics report parsing, ratio → timestamp conversion, spike detection |
| `app/media/ffmpeg.py` | FFmpeg/FFprobe detection (processing arrives in Module E) |

### packages

- `@cliprush/shared-types`: enums (kept in sync with Python and Postgres by `apps/worker/tests/test_contract_sync.py`), domain types, the TypeScript scoring port, and `fixtures/scoring-vectors.json`, which both scoring implementations must satisfy.
- `@cliprush/api-contracts`: Zod schemas for forms and the web ⇄ worker contract; mirrored by Pydantic models in `apps/worker/app/api/schemas.py`.

Both packages ship TypeScript source and are compiled by Next (`transpilePackages`), so there is no build step.

## Processing pipeline

```
Project created ─► metadata_fetch ─► (user uploads authorised source) ─► media_extract
      ─► retention_fetch (own channel only) ─► ai_analysis ─► highlight_scoring
      ─► user review ─► clip_render ─► caption_generate ─► export_bundle
```

Each arrow is a `processing_jobs` row plus a queued Redis job. Implemented handlers: `diagnostic`, `metadata_fetch`, `retention_fetch`. The API returns **501** for job types without a handler instead of queueing work nothing can run.

## Public Video Discovery

A second, independent discovery path that works on **any public video**, using only official public data. It never touches the video or audio.

```
Data API videos.list  → description → chapters (0:00 start, ≥ 3, each ≥ 10 s)
Data API commentThreads.list (relevance order, capped pages) → timestamps in comment text
        → cluster within a 30 s window → score → highlight_candidates (detector = comment_timestamps)
```

Score = weighted, re-normalised blend of: mentions (35%, at most 3 per commenter so spam cannot win), engagement (20%), distinct commenters (25%), chapter context (10%), excited wording (10%). Missing signals (a video with no chapters) are excluded, not scored as zero. Weights are configurable hypotheses stored with each candidate.

The score measures **audience interest, not proof of what happens on screen**. Categories are guessed from comment wording, labelled unverified, and no confidence value is stored. Only short comment snippets and counts are kept (no usernames). A candidate needs at least two different commenters. This path is separate from the retention path (own channel) and the two can be combined later.

## Highlights from the video file

`highlight_detect` (ADR 0013) finds moments in an uploaded video in two stages: loudness of the whole audio track compared with the minute around it (cheap: seconds), then motion measured only around the 16 loudest peaks and at 12 reference points (decoding video is the expensive part, so this keeps the cost roughly constant for long streams). Signal scores are percentiles within the video and go through the shared scoring engine with replay, retention and dialogue marked unavailable. The best 10 are stored as `highlight_candidates` (detector `media_signals`) with per-signal `highlight_scores`, and the Highlights page ranks them with **Create short** buttons. Measured: about 45 s for a 16.6-minute 720p H.264 video, about 73 s for an 18.8-minute 1080p VP9 one.

## Making a short

```
Browser ─► Supabase Storage (source-videos, private; RLS by workspace folder)        upload with progress
web     ─► source_videos row (rights attested) + media_extract job
worker  ─► ffprobe over a signed URL ─► source ready (duration, size, fps, codecs); project leaves "awaiting source"
user    ─► Create short (from a moment) ─► clips row ─► editor: trim, framing, caption style, live preview
worker  ─► caption_generate: ffmpeg extracts the clip's 16 kHz audio ─► faster-whisper (word timestamps) ─► captions rows
worker  ─► clip_render: crop/fit to 1080x1920 + burn ASS captions + H.264/AAC ─► clip-renders bucket + thumbnail
user    ─► signed download URL (short-lived, RLS-checked)
```

**Source access.** The worker fetches each source once into a local, size-limited cache (`SOURCE_CACHE_DIR`, `SOURCE_CACHE_MAX_GB`, least recently used evicted first) and every short made from it reads that copy. This replaced reading the file over HTTP: measured on a real 148 MB MP4, extracting 30 s of audio took about 75 s over HTTP (keep-alive did not help) against 1.3 s to fetch once and 0.1 s locally. A source larger than the whole cache is not copied and falls back to a signed URL (slow but works); downloads are verified against the recorded size and written atomically. Probing a new upload also reads the cached copy: probing over HTTP timed out on 250 MB+ files and once reported "no video stream" for a valid 444 MB file. Cover-art images attached to a video are ignored when finding the video stream. FFmpeg runs with `-protocol_whitelist file,http,https,tcp,tls,crypto`.

**Captions on render.** `clip_render` accepts `autoCaptions`: if the short has no captions it listens for speech first, so one click gives a captioned short. Footage with no speech (game sound and music only) correctly yields no captions; the editor says so and lets you add captions by hand (text, start and end), which render exactly like generated ones.

**Audio.** Each short has an audio mix (`clips.audio`): game audio volume (0 mutes it), optional background music from the workspace's library (which part of the song, volume, fade-out) and an optional voiceover that reads aloud the captions marked **Speak** with an open-source Piper voice (`app/media/voice.py`). Captions transcribed from the video's own speech are not spoken unless marked (the game or streamer is already saying them); captions typed in the editor are marked by default. The render mixes them in the same FFmpeg command (`app/media/audio.py`): the voice is placed at each caption's start, sped up by at most 35% (then cut) if it would run into the next caption, and the game audio and music are ducked to 25% while it speaks. A limiter catches peaks; a short with no audio at all is rendered without an audio track. Music files are cached like sources. See ADR 0011.

**Captions** are generated as an ASS subtitle file (`app/captions/ass.py`) and burned in by FFmpeg's `subtitles` filter (libass). The style model is shared with the editor: sizes are pixels at 1080×1920, top and bottom anchors are 14% and 16% of the height, so the preview matches the render. Three animations: plain lines, word-by-word *pop* (only spoken words are shown, so the line stays centred), and *karaoke* sweep. All caption text is untrusted: override blocks, braces, backslashes and line breaks are stripped before it reaches the subtitle file.

**Framing.** *Fill* crops the largest 9:16 window (`plan_crop`), positioned by a 0 to 1 slider. *Balanced* crops a 4:5 window (also slidable) to 1080×1350 and centres it over a blurred copy of the frame. *Fit* scales the whole frame to the width over the same blurred background. Output frame rate is 60 fps if the source is 50 fps or more, otherwise 30.

**Quality.** Measured on a real 1080p clip (sharpness = variance of the Laplacian in the centre of the frame): old Fill 7.9, new Fill 11.1, Balanced 23.6, Fit 129. A 16:9 source cropped for *Fill* keeps only 606 of 1920 pixel columns and is enlarged 1.8×, so it can never be as sharp as the source; *Balanced* enlarges only 1.25×. What we do: Lanczos scaling with accurate rounding and full-chroma interpolation, mild luma sharpening scaled to the enlargement (none on downscales, capped to avoid halos), H.264 at CRF 17 (`RENDER_CRF`, preset `RENDER_PRESET`, veryfast by default because the preset did not change sharpness, only file size and time), a 20 Mbps peak cap, explicit BT.709 colour tags, AAC at 192 kb/s, and loudness normalised to −14 LUFS (YouTube's playback level) unless switched off. The blurred background is blurred at quarter size, which made Balanced/Fit renders about 3× faster with no visible difference. The best way to get a sharper short is a sharper source: upload the original recording (1440p/4K, high bitrate) rather than a re-downloaded copy.

**Timing.** Caption times are relative to the clip start. When the editor moves the start handle, captions shift with it (`shiftSegments`); editing a line's text re-spaces its words evenly.

**Idempotent and recoverable.** Each job overwrites its own outputs, so retries are safe. A failed render marks the clip `failed` with the reason; a failed probe marks the source `failed` and offers Retry.

## YouTube channel connection

```
Browser ─► /api/youtube/connect  (web)  set httpOnly cookie {state, PKCE verifier}; 302 to Google consent
Google  ─► /api/youtube/callback (web)  check state; resolve user + org under RLS
web     ─► POST /youtube/connections (worker, Bearer)   {code, verifier, redirectUri, org, user}
worker  ─► Google: exchange code (client secret + PKCE), check scopes, userinfo (sub), channels.list?mine
worker  ─► Supabase: upsert youtube_connections; AES-256-GCM(refresh token, AAD = connection id) → secrets table
```

The web app never sees a Google token, the client secret or the encryption key. Disconnecting revokes the grant at Google and deletes the ciphertext. `retention_fetch` decrypts the refresh token only in memory, for one access-token refresh per job.

## Job lifecycle

1. The web server inserts a `processing_jobs` row as the user (RLS allows `insert` only, with `status` defaulting to `queued`). `(organization_id, idempotency_key)` is unique.
2. The web server calls `POST {WORKER_API_URL}/jobs` with the same `jobId` and the `Authorization: Bearer <WORKER_API_SECRET>` header (`lib/jobs/start-job.ts`). If that call fails, the row stays `queued`. The runner's **reconciler** re-enqueues `queued` rows older than `WORKER_RECONCILE_INTERVAL_SECONDS`, so Postgres acts as an outbox and no request is lost.
3. The worker API stores the job hash in Redis and pushes the id onto `ready`. A repeated idempotency key returns `duplicate: true` and enqueues nothing.
4. The runner claims the job with `BLMOVE ready → processing`, sets a lease key (TTL `WORKER_LEASE_SECONDS`) and increments `attempts`.
5. The handler runs in a private temp dir, which is always deleted. A heartbeat thread keeps the lease alive, and progress goes to Redis and Supabase.
6. Outcome:
   - success → `succeeded`, progress 100, result stored.
   - `RetryableJobError` or an unexpected exception → if attempts remain, back to `queued` with exponential backoff (`base × 2^(n-1)`, capped) via the `delayed` ZSET; otherwise `failed` and the job moves to the dead-letter list.
   - `PermanentJobError` → `failed` immediately.
7. If a worker crashes, its lease expires and `recover_stale()` (run on every loop) re-queues the job. Delivery is therefore **at-least-once**, and **handlers must be idempotent**.
8. On start-up the runner deletes job temp dirs older than `WORKER_TEMP_MAX_AGE_HOURS`.

Postgres is the durable record users see. Redis holds operational state; job hashes expire after 7 days, and Redis runs with AOF persistence so queued jobs survive a restart.

## Highlight scoring

```
final = Σ score_s × w_s / Σ w_s      over signals s whose score is available
coverage = Σ w_s (available) / Σ w_s (all)
```

Missing signals are excluded rather than counted as zero, so a video without replay data is not penalised. No available signals gives `final = null`. Per-signal scores (`highlight_scores`), the final score, coverage, the weights snapshot and the scoring version are stored separately on the candidate, so scores stay explainable after the weights change.

## Replay Intelligence

- **Own channel:** YouTube Analytics API v2 `reports.query` with dimension `elapsedVideoTimeRatio` and metrics `audienceWatchRatio` and `relativeRetentionPerformance`. Each point spans from the previous ratio to its own ratio × duration. Spikes are found by detrending with a rolling median, scoring residuals with a robust z-score (median/MAD with a noise floor), and ignoring the intro drop-off. These parameters are starting heuristics to tune on real data.
- **Other creators:** the official APIs expose no replay or retention timestamps. The signal is stored as `unavailable` with a reason, and scoring re-normalises around it.

## Security

| Concern | Control |
|---|---|
| Tenant isolation | `organization_id` on every row, RLS on every table, `is_org_member()` helper (SECURITY DEFINER, pinned `search_path`) |
| Cross-tenant references | Composite FKs `(parent_id, organization_id)` |
| Users forging pipeline state | Column-level GRANTs: users cannot set job status, scores, render outputs or clip status |
| OAuth tokens | `youtube_connection_secrets` has RLS with no policies (service role only); refresh tokens are handled only by the worker, AES-256-GCM encrypted with `TOKEN_ENCRYPTION_KEY` and bound to their row; PKCE + a constant-time state check protect the redirect; scopes are read-only and verified after the exchange |
| Service-role key | Only in the worker environment; the web app never uses it |
| Worker API | Bearer secret (≥ 32 chars, constant-time compare); bound to localhost in Compose |
| Redis | Not exposed publicly (bound to 127.0.0.1 locally); no direct access from Vercel |
| Storage | Private buckets; paths must start with the caller's organization id; signed URLs for download |
| Open redirects | `safeRedirectPath()` on login/callback `next` parameters |
| Command injection | FFmpeg is invoked with argument lists only, never a shell |
| YouTube compliance | No media download from YouTube; uploads require a rights attestation (`rights_basis`, `rights_attested_by`) |

## Risks

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| 1 | **Supabase Free caps uploads at 50 MB per file**; stream recordings are several GB. Local Supabase has no such cap (bucket limit set to 50 GiB) | Uploads impossible on hosted Free | Develop on local Supabase. For production: Supabase Pro (configurable limit, resumable TUS uploads) **or** an S3-compatible adapter (Cloudflare R2: 10 GB free, no egress fees). Uploads are resumable (TUS, 6 MB pieces, continue after a dropped connection or a reload; ADR 0012), tested with a real 275 MB file. Resumable uploads do not lift the Free plan's per-file cap. |
| 2 | CPU cost of processing multi-hour video on a cheap VPS | Slow jobs, budget overrun | Analyse audio first (cheap), sample frames sparsely and densely only around audio/retention peaks, cap source length |
| 3 | Vision API cost per stream hour | Budget overrun | Pluggable provider, frame budget per job, run vision only on pre-filtered windows, show cost estimate before running |
| 4 | Google OAuth verification for YouTube scopes | Limited to 100 test users until verified | Start verification early; request read-only scopes only |
| 5 | Most Replayed data is not in official APIs | Replay signal missing for other creators' videos | Treat as unavailable (designed in); never scrape |
| 6 | At-least-once job delivery | Duplicate side effects | Idempotent handlers (upserts, deterministic output paths), idempotency keys |
| 7 | Worker status writes to Supabase can fail (logged, not retried) | UI shows stale job state | Queued rows are already reconciled (DB → Redis); the reverse status repair (Redis → DB) is still to do |
| 12 | Google OAuth app in *Testing* mode | Refresh tokens expire after 7 days; at most 100 test users | Submit for verification before public launch; expired grants are marked as needing a reconnect |
| 8 | Transcription on CPU is slow | Long processing times | faster-whisper (int8) with a small model, or a paid API behind the provider interface with explicit cost |
| 9 | Vercel Hobby plan is non-commercial | Must upgrade before charging users | Vercel Pro (about US$20/month) at SaaS launch |
| 10 | Next.js 16 Cache Components is new | Build-time surprises | The build fails loudly on mistakes; keep request reads inside Suspense |
| 11 | Clip-processing durations exceed serverless limits | — | Already avoided: the web app never processes video |
| 13 | Whisper on CPU is slow, and the model downloads on first use | A short's captions take seconds to minutes, not instant | `base` model by default (about 3 s for 8 s of audio here); `WHISPER_MODEL` is configurable; the Docker image caches models in a volume |
| 14 | Caption font differs between machines | Render differs from the preview | Docker image installs Inter; locally set `CAPTION_FONTS_DIR`. Without a matching font libass substitutes a similar one |
| 16 | Copyrighted music in shorts | YouTube claims or mutes the Short; legal exposure | Uploader attests rights; the editor warns that popular songs need a licence; no bundled music |
| 17 | Text-to-speech voice licences | Most open voices are non-commercial | Only CC0, public-domain and CC BY 4.0 Piper voices are offered (ADR 0011); credit CC BY voices at launch |
| 15 | Reading video over HTTP is very slow for many MP4s | A short took minutes instead of seconds | Fixed: sources are cached locally (see Making a short). Cost: disk space up to `SOURCE_CACHE_MAX_GB`, plus a one-time fetch per source |

## Cost estimate (indicative; verify current pricing)

| Item | Launch choice | Approx. monthly |
|---|---|---|
| Web hosting | Vercel Hobby (personal use) → Pro for SaaS | ₹0 → ~₹1,700 |
| Database/Auth/Storage | Supabase Free (pauses after 7 days of inactivity) → Pro | ₹0 → ~₹2,100 |
| Worker + Redis | Small VPS (2 vCPU / 4 GB) running Docker Compose | ~₹400–₹1,200 |
| Object storage for large sources | Cloudflare R2 (10 GB free) | ₹0 to start |
| YouTube Data/Analytics APIs | Free quota (Data API: 10,000 units/day) | ₹0 |
| FFmpeg, Redis, Whisper (open-source) | Self-hosted | ₹0 |
| Vision API | Not chosen yet; usage-based | Budget explicitly before enabling |

A personal-use setup fits about ₹400–₹1,200 per month. A commercial SaaS on Vercel Pro and Supabase Pro exceeds ₹3,000 per month before vision API costs.

## Decisions

See [docs/decisions](decisions/) for the reasoning behind the main choices.
