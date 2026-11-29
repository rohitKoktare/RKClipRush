# API

## Worker API: `GET /capabilities` (Bearer) reports optional features: `{"scriptWriter": {"available", "provider", "model", "paid"}}`.

## Web app (apps/web)

### Route handlers

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/api/health` | public | Integration status (`ok` / `unconfigured` / `down` for Supabase, the worker, and the YouTube/Google credentials configured on the worker). Never contains secrets. Always 200; `status: "degraded"` when a configured component is down. |
| GET | `/auth/callback` | public | Exchanges a magic-link/OAuth `code` for a session cookie, then redirects to a validated `next` path. |
| POST | `/auth/signout` | session | Signs out and redirects to `/login` (POST only, so links and prefetches cannot trigger it). |
| GET | `/api/youtube/connect` | session | Starts channel connection: sets a 10-minute httpOnly cookie (CSRF state + PKCE verifier) and redirects to Google consent with read-only scopes, `access_type=offline`, `prompt=consent`. |
| GET | `/api/youtube/callback` | session | Google's redirect target. Verifies the state (constant-time), then passes the code + verifier to the worker. Redirects to `/settings?youtube=connected`, `denied` or `error` (with `message`). |

Response of `/api/health` (schema: `webHealthResponseSchema`):

```json
{
  "status": "ok",
  "version": "0.2.0",
  "components": {
    "supabase": { "status": "unconfigured", "detail": "NEXT_PUBLIC_SUPABASE_* not set" },
    "worker": { "status": "ok" },
    "youtubeDataApi": { "status": "ok", "detail": "configured on the worker" },
    "googleOAuth": { "status": "unconfigured", "detail": "GOOGLE_OAUTH_CLIENT_ID not set in the web app" }
  }
}
```

### Server actions

| Action | Input (Zod) | Behaviour |
|---|---|---|
| `createProject` (`app/(app)/import/actions.ts`) | `createProjectRequestSchema`: `{ title, youtubeUrl }`; the URL is transformed into an 11-character video ID | Inserts a `projects` row as the user (RLS) in their default organization and redirects to the project. Returns `{ ok: false, error, fieldErrors? }` on failure, or in demo mode. |
| `startProjectJob` (`app/(app)/projects/[projectId]/actions.ts`) | `startProjectJobRequestSchema`: `{ projectId, type: "metadata_fetch" or "retention_fetch", requestId }` | Checks preconditions (link, metadata, connected channel), reuses an active job of the same type, inserts `processing_jobs` as the user and dispatches to the worker. Returns `{ ok, jobId, existing, dispatched }`; `dispatched: false` means the reconciler will pick it up. |
| `registerSourceVideo` (`projects/[projectId]/actions.ts`) | `registerSourceRequestSchema`: path, filename, MIME type, size, `rightsBasis`, `rightsConfirmed: true` | Records a file the browser already uploaded to `source-videos` (path must be inside the project's folder), attests rights, queues `media_extract`. |
| `createClip` (same file) | `createClipRequestSchema`: `{ projectId, sourceVideoId, startSeconds, endSeconds?, candidateId?, title? }` | Creates a short (default 30 s, max 60 s, clamped to the video) with the Bold Pop style and returns its id. Requires a ready source. |
| `startProjectJob` also accepts `targetId` | source video id (`media_extract`) or clip id (`caption_generate`, `clip_render`) | Checks the target belongs to the project and that the clip's source is ready. |
| `updateClip` (`clips/[clipId]/actions.ts`) | `updateClipRequestSchema`: title, start/end (≤ 60 s span), target duration, template, caption style, crop `{ mode: fill or fit, centerX }` | Saves the editor state. |
| `saveCaptions` (same file) | `saveCaptionsRequestSchema`: segments with word timings and `voiced` (default false) | Replaces the clip's captions. `voiced` lines are read by the voiceover. |
| `updateClip` `audio` field | `audioSettingsSchema`: `originalVolume`, `music` (`trackId`, `startAt`, `volume`, `fadeOut`) or null, `voiceover` (`enabled`, `voice`, `speed`, `volume`, `duck`) | Saved to `clips.audio`. A music track must belong to the clip's workspace and start before the song ends. |
| `createExport` (`clips/actions.ts`) | `createExportRequestSchema`: 1 to 50 clip ids | Checks the shorts are rendered and in one workspace (RLS), records the export and its items, queues `export_bundle`. |
| `saveCaptionTemplate` / `deleteCaptionTemplate` (`caption-templates/actions.ts`) | name + `captionStyleSchema` / template id | Saves or deletes a workspace caption template (system presets cannot be changed). |
| `registerAudioTrack` (`projects/[projectId]/actions.ts`) | `registerAudioTrackRequestSchema`: title, path, audio MIME type, size (≤ 100 MiB), length (≤ 1 h), `rightsBasis`, `rightsConfirmed: true` | Adds a file the browser uploaded to `audio-tracks` (path must be `{org}/audio/…`) to the workspace's music library. |
| `deleteAudioTrack` (same file) | track id | Deletes the track and its file. Shorts that used it render without music. |
| `disconnectYouTubeChannel` (`app/(app)/settings/actions.ts`) | connection id (UUID) | Verifies membership via RLS, then asks the worker to revoke and delete the token. |

`createProject` also queues a `metadata_fetch` job right after creating the project.

All input is validated with the shared Zod schemas on the server, even when the client already validated it.

## Worker (apps/worker)

Base URL: `WORKER_API_URL` (local: `http://localhost:8000`). Wire format is camelCase JSON.

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | public | Liveness: `{"status":"ok","version":"0.2.0"}` |
| GET | `/ready` | public | Readiness: Redis, Supabase/YouTube/Google configuration (no API calls), FFmpeg/FFprobe, queue counts. 200 when Redis is up, else 503. |
| POST | `/jobs` | Bearer | Enqueue a job |
| GET | `/jobs/{jobId}` | Bearer | Job status from Redis |
| POST | `/youtube/connections` | Bearer | Finish Google OAuth: exchange code (PKCE), verify scopes, store encrypted refresh token, link matching projects |
| POST | `/youtube/connections/{id}/disconnect` | Bearer | Revoke at Google, delete stored token, unlink projects |

Auth header: `Authorization: Bearer <WORKER_API_SECRET>`. Only the Next.js server calls these endpoints; the secret must never reach the browser.

### POST /jobs

Request (`enqueueJobRequestSchema` / `EnqueueJobRequest`):

```json
{
  "jobId": "4f1c2b9e-8a5d-4c3e-9f1a-2b3c4d5e6f70",
  "type": "diagnostic",
  "idempotencyKey": "project-123:metadata_fetch:v1",
  "payload": {},
  "maxAttempts": 3
}
```

| Status | Meaning |
|---|---|
| 202 | `{"jobId": "...", "duplicate": false}`. With `duplicate: true`, the idempotency key (or job id) was already seen and the existing job id is returned. |
| 401 | Missing or invalid bearer token |
| 422 | Validation error (unknown fields are rejected) |
| 501 | Job type has no handler yet (only `diagnostic` is implemented) |
| 503 | Redis unavailable |

`jobId` should be the id of the matching `processing_jobs` row so the worker can mirror status into it.

### GET /jobs/{jobId}

```json
{
  "jobId": "4f1c2b9e-...",
  "type": "diagnostic",
  "status": "succeeded",
  "progress": 100,
  "stage": "Done",
  "attempts": 1,
  "maxAttempts": 3,
  "errorCode": null,
  "errorMessage": null
}
```

`status` is one of `queued | running | succeeded | failed | cancelled`. A job waiting for a retry shows `queued` with the last `errorCode`.

### POST /youtube/connections

Request (`connectYouTubeRequestSchema` / `ConnectYouTubeRequest`):

```json
{
  "code": "<one-time code from Google>",
  "codeVerifier": "<PKCE verifier, 43-128 chars>",
  "redirectUri": "http://localhost:3000/api/youtube/callback",
  "organizationId": "<uuid>",
  "userId": "<uuid>"
}
```

| Status | Meaning |
|---|---|
| 200 | `{"connectionId", "channelId", "channelTitle", "linkedProjects"}` |
| 400 | User-facing `detail`: missing permission, no refresh token, account without a channel, or a rejected code |
| 502 | Google or the database is temporarily unavailable |
| 503 | Not configured on the worker |

### Job types

| Type | Handler | Payload | Notes |
|---|---|---|---|
| `diagnostic` | ✅ | `{"fail"?: "permanent"}` | FFmpeg/FFprobe, temp storage and progress check. |
| `metadata_fetch` | ✅ | `{"projectId"}` | YouTube Data API `videos.list` (1 quota unit). Saves `projects.youtube_metadata` and links the project to a connected channel. For other creators' videos it marks retention/replay as unavailable, with the reason. |
| `retention_fetch` | ✅ | `{"projectId"}` | Own channel only. Refreshes the access token, calls Analytics `reports.query` (`elapsedVideoTimeRatio` × `audienceWatchRatio`, `relativeRetentionPerformance`, `audienceType==ORGANIC`), upserts `retention_points`, detects spikes, and upserts the `audience_retention` and `replay_intensity` signals. No data yet → signals `unavailable` with the reason (the job still succeeds). Revoked grant → connection marked `revoked`, error `youtube_reauth_required`. |
| `public_discovery` | ✅ | `{"projectId"}` | Any public video. Reads metadata and the description (chapters), then up to `DISCOVERY_MAX_COMMENT_PAGES` pages of public comments (1 quota unit each, 100 comments per page). Extracts timestamps, clusters mentions within `DISCOVERY_WINDOW_SECONDS`, scores each moment and replaces this project's `comment_timestamps` candidates (idempotent). Comments disabled → succeeds with `available: false`. Result: counts of comments, mentions, chapters and candidates. |
| `media_extract` | ✅ | `{"projectId","sourceVideoId"}` | ffprobe over a signed URL. Marks the source `ready` with duration, size, fps and codecs (or `failed` with the reason). Moves a project from `awaiting_source` to `ready_for_review`. |
| `caption_generate` | ✅ | `{"projectId","clipId"}` | Extracts the clip's audio, runs faster-whisper with word timestamps, replaces the clip's `captions` (times relative to the clip start). No speech found is a success with zero segments. |
| `export_bundle` | ✅ | `{"projectId","exportId"}` | Builds a ZIP of the export's rendered shorts (MP4, stored uncompressed) with an `.srt` per short and a README, uploads it to `exports/{org}/exports/{id}.zip`, sets `ready` and `expires_at` (+7 days). First deletes the workspace's expired ZIPs. Max 50 shorts and 4 GB. |
| `script_generate` | ✅ | `{"projectId","clipId","tone","hint?"}` | Drafts a voiceover script with the configured provider (ADR 0014). Result: `lines` (`start`, `end`, `text`), `provider`, `model`, `usage`. Writes nothing; the editor inserts the draft on request. Fails with `not_configured` when no provider is set, `quota_exceeded` past `SCRIPT_DAILY_LIMIT`. |
| `highlight_detect` | ✅ | `{"projectId","sourceVideoId"}` | Finds the 10 best moments in a ready source video from loudness and motion; replaces this project's `media_signals` candidates and their per-signal scores. Result: `candidates`, `audioPeaks`, `motionMeasured`. |
| `clip_render` | ✅ | `{"projectId","clipId"}` | Renders a 1080×1920 H.264/AAC MP4 with burned-in captions to the `clip-renders` bucket plus a thumbnail, and marks the clip `rendered` (or `failed` with the reason). Mixes the audio from `clips.audio` (game audio, music, voiceover). The result includes `music`, `musicMissing` (the track was deleted, so it rendered without music), `voiceoverLines`, `voiceoverSpedUp` and `voiceoverTrimmed`. |
| `ai_analysis`, `highlight_scoring`, `export_bundle` | — | | Planned. Rejected with 501. |

Error codes users may see: `not_configured`, `project_not_found`, `no_youtube_link`, `youtube_video_unavailable`, `metadata_missing`, `video_not_ready`, `not_own_channel`, `youtube_reauth_required`, `token_decrypt_failed`, `google_api_error`. These are retried automatically: `google_api_retry`, `db_unavailable`.

## Contracts

TypeScript schemas live in `packages/api-contracts` and are mirrored by Pydantic models in `apps/worker/app/api/schemas.py`. Enum values are checked across TypeScript, Python and SQL by `apps/worker/tests/test_contract_sync.py`. When you change a contract, update both sides.
