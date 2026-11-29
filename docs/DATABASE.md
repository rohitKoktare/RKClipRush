# Database

Supabase Postgres 17. Schema source: [`supabase/migrations/`](../supabase/migrations/).

| Migration | Contents |
|---|---|
| `20261128000000_initial_schema.sql` | Enums, tables, indexes, triggers, grants, RLS policies, sign-up bootstrap |
| `20261128000100_storage.sql` | Private buckets and `storage.objects` policies |
| `20261128000200_caption_presets.sql` | The 3 system caption templates (product data, not seed) |
| `20261129000000_public_discovery.sql` | `public_discovery` job type and discovery details on candidates |
| `20261130000000_audio.sql` | `audio_tracks` music library, `clips.audio` mix settings, private `audio-tracks` bucket |
| `20261130000100_caption_voiceover.sql` | `captions.voiceover`: whether the voiceover speaks a caption (default false) |
| `20261130000200_highlight_detect.sql` | `highlight_detect` job type (highlights from sound and motion) |
| `20261130000300_script_generate.sql` | `script_generate` job type (AI voiceover drafts; results live in the job) |
| `20261130000400_exports_across_projects.sql` | `exports.project_id` nullable: a ZIP may hold shorts from several projects |

## Ownership model

```
auth.users ──1:1── profiles ──► default_organization_id
     │
     └── organization_members (role: owner | admin | member) ──► organizations ──1:1── subscriptions
                                                                       │
                     every business table has organization_id ─────────┘
```

- When a user signs up, the `on_auth_user_created` trigger creates a profile, a personal organization, an owner membership and a free subscription.
- Child rows reference parents with composite FKs `(parent_id, organization_id) → parent(id, organization_id)`, so a row can never point at another organization's data.
- Teams later become additional organizations; no data migration is needed.

## Tables

| Table | Purpose | Written by |
|---|---|---|
| `organizations` | Workspace | trigger; owners/admins may rename |
| `organization_members` | Membership + role | trigger (team management later) |
| `profiles` | Display name, default workspace | user (own row) |
| `subscriptions` | Plan and billing state per org | service role (billing webhooks) |
| `youtube_connections` | Connected channel (public part) | service role (OAuth callback) |
| `youtube_connection_secrets` | Encrypted refresh/access tokens | **service role only** |
| `projects` | One livestream: YouTube id, metadata snapshot, status | user (title, archive); worker (status, metadata) |
| `source_videos` | Authorised upload + ffprobe info + rights attestation | user registers; worker probes |
| `processing_jobs` | Durable job record (status, progress, attempts, error, result) | user queues; worker updates |
| `video_signals` | Availability of each scoring signal per project, with reason | worker |
| `retention_points` | Analytics retention curve (ratio, timestamp, watch ratio, relative performance) | worker |
| `highlight_candidates` | Detected moments + final score, coverage, weights snapshot | worker; user reviews |
| `highlight_scores` | Per-signal score, weight, effective weight | worker |
| `caption_templates` | System presets (`organization_id` null) and workspace templates | user (workspace templates) |
| `clips` | Trim window, target length, caption style, audio mix, render output | user edits; worker renders |
| `audio_tracks` | The workspace's music library: file, length, rights attestation | user |
| `captions` | Caption segments with word timings (relative to clip start) | worker (transcription); user edits |
| `exports` / `export_items` | Single or ZIP export requests and their clips | user requests; worker fulfils |

All tables have a UUID primary key and `created_at`/`updated_at` columns (`updated_at` maintained by trigger).

## Notable constraints

- `projects.youtube_video_id` must match `^[A-Za-z0-9_-]{11}$`.
- `clips.target_duration` ∈ {15, 30, 45, 60}; the clip span must be ≤ 61 s (tolerance for keyframes); output is fixed at 1080 × 1920; `output_fps` ∈ {30, 60}.
- `video_signals`: a `reason` is required unless `availability = 'available'`.
- `highlight_scores`: `score` is non-null **if and only if** the signal is available, so unavailable signals are never stored as 0.
- `processing_jobs`: `unique (organization_id, idempotency_key)`.
- `source_videos.storage_path` must start with the organization id (enforced in the insert policy); `rights_basis` is required.

## Access control

1. Supabase grants all privileges to `anon`/`authenticated` by default. The migration **revokes everything**, then grants back `select` plus specific writable columns per table.
2. `anon` has no table access at all.
3. RLS filters rows with `is_org_member(organization_id)` and `has_org_role(...)`.
4. The worker uses the service-role key, which bypasses RLS, for pipeline writes.

| Users may write | Columns |
|---|---|
| `projects` insert | `organization_id, created_by, title, youtube_video_id, status` (status limited to draft/awaiting_source) |
| `projects` update | `title, status` (only draft/awaiting_source/archived) |
| `source_videos` insert | file info + `rights_basis`, `rights_attested_by` (must be self) |
| `processing_jobs` insert | `type, idempotency_key, payload, max_attempts, …` (no status/progress) |
| `highlight_candidates` update | `review_status, reviewed_by, reviewed_at` |
| `clips` insert/update | trim, target length, caption template/style, crop, `audio`, fps (no status/output paths) |
| `audio_tracks` | insert (path must start with the org id, rights attested by self), rename, delete |
| `captions` | full CRUD within the org |

## Storage

| Bucket | Path | Access |
|---|---|---|
| `source-videos` | `{org_id}/{project_id}/{file}` | members upload, read and delete |
| `clip-renders` | `{org_id}/{project_id}/{file}` | members read; worker writes |
| `exports` | `{org_id}/{project_id}/{file}` | members read; worker writes |
| `audio-tracks` | `{org_id}/audio/{file}` | members upload, read and delete (100 MiB, audio types only) |

All buckets are private. Note that the Supabase Free plan limits single uploads to 50 MB (see Risk 1 in ARCHITECTURE.md).

## Verification

`supabase/tests/verify_migrations.py` applies all migrations to a throwaway Postgres (pip-installable, no Docker) on top of small Supabase stubs, then checks 16 behaviours: sign-up bootstrap, tenant isolation, anon lockout, column grants, idempotency, secret isolation, composite FKs, storage path policies, score/availability consistency and clip rules. Before deploying, also run `supabase db reset` against the real local Supabase stack.

## Changing the schema

1. `supabase migration new <name>`, then write SQL (never edit an applied migration).
2. If you add or change an enum, update `packages/shared-types/src/enums.ts` and `apps/worker/app/domain/enums.py`; `test_contract_sync.py` fails otherwise.
3. Run `python supabase/tests/verify_migrations.py` and `supabase db reset`.
