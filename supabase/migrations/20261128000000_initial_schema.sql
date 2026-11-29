-- =============================================================================
-- ClipRush AI: initial schema
-- =============================================================================
-- Ownership model
--   Every business row carries organization_id. A user gets a personal
--   organization on sign-up (see handle_new_user). Teams later become more
--   organizations; no data migration is needed.
--
--   Child tables reference their parent with a composite foreign key
--   (parent_id, organization_id) -> parent(id, organization_id), so a row can
--   never point at a parent that belongs to a different organization.
--
-- Access model
--   * RLS is enabled on every table.
--   * The browser and Next.js use the publishable key + user JWT, so they act
--     as the `authenticated` role and are limited by the policies below.
--   * The Python worker uses the secret (service-role) key and bypasses RLS.
--     Anything that represents pipeline output (job status, signals,
--     retention, candidates, scores, render outputs) is written only by it.
--   * Column-level GRANTs restrict which columns users can write where a
--     table is partly user-editable (e.g. clips, highlight review status).
--   * OAuth tokens live in youtube_connection_secrets, which has RLS enabled
--     and no policies, so only the service role can read it.
--
-- Keep enum values in sync with packages/shared-types/src/enums.ts and
-- apps/worker/app/domain/enums.py (enforced by apps/worker/tests/test_contract_sync.py).
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Enum types
-- -----------------------------------------------------------------------------
create type public.org_role as enum ('owner', 'admin', 'member');

create type public.project_status as enum (
  'draft', 'awaiting_source', 'processing', 'ready_for_review',
  'exporting', 'completed', 'failed', 'archived'
);

create type public.job_type as enum (
  'diagnostic', 'metadata_fetch', 'retention_fetch', 'media_extract',
  'ai_analysis', 'highlight_scoring', 'clip_render', 'caption_generate', 'export_bundle'
);

create type public.job_status as enum ('queued', 'running', 'succeeded', 'failed', 'cancelled');

create type public.signal_type as enum (
  'replay_intensity', 'visual_excitement', 'audio_excitement',
  'audience_retention', 'dialogue_context'
);

create type public.signal_availability as enum ('available', 'unavailable', 'error');

create type public.highlight_category as enum (
  'police_chase', 'car_crash', 'explosion', 'combat',
  'funny_npc', 'unexpected_event', 'exciting_reaction', 'other'
);

create type public.review_status as enum ('pending', 'approved', 'rejected');

create type public.clip_status as enum ('draft', 'rendering', 'rendered', 'failed');

create type public.export_kind as enum ('single', 'batch_zip');

create type public.export_status as enum ('queued', 'processing', 'ready', 'failed', 'expired');

create type public.source_video_status as enum ('pending_upload', 'uploaded', 'probing', 'ready', 'failed');

create type public.rights_basis as enum ('own_content', 'licensed', 'written_permission');

create type public.youtube_connection_status as enum ('active', 'revoked', 'error');

create type public.subscription_plan as enum ('free', 'creator', 'pro');

create type public.subscription_status as enum ('active', 'trialing', 'past_due', 'canceled', 'incomplete');

-- -----------------------------------------------------------------------------
-- Shared trigger: maintain updated_at
-- -----------------------------------------------------------------------------
create function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

-- -----------------------------------------------------------------------------
-- Organizations and membership
-- -----------------------------------------------------------------------------
create table public.organizations (
  id          uuid primary key default gen_random_uuid(),
  name        text not null check (char_length(name) between 1 and 120),
  is_personal boolean not null default false,
  created_by  uuid references auth.users (id) on delete set null,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);

create table public.organization_members (
  id              uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations (id) on delete cascade,
  user_id         uuid not null references auth.users (id) on delete cascade,
  role            public.org_role not null default 'member',
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  unique (organization_id, user_id)
);
create index organization_members_user_id_idx on public.organization_members (user_id);

create table public.profiles (
  id                      uuid primary key references auth.users (id) on delete cascade,
  display_name            text check (char_length(display_name) <= 120),
  avatar_url              text,
  default_organization_id uuid references public.organizations (id) on delete set null,
  created_at              timestamptz not null default now(),
  updated_at              timestamptz not null default now()
);
create index profiles_default_organization_id_idx on public.profiles (default_organization_id);

-- RLS helpers. SECURITY DEFINER so policies on organization_members do not
-- recurse; search_path is pinned to avoid hijacking.
create function public.is_org_member(org uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.organization_members m
    where m.organization_id = org
      and m.user_id = (select auth.uid())
  );
$$;

create function public.has_org_role(org uuid, roles public.org_role[])
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.organization_members m
    where m.organization_id = org
      and m.user_id = (select auth.uid())
      and m.role = any (roles)
  );
$$;

revoke execute on function public.is_org_member(uuid) from public, anon;
revoke execute on function public.has_org_role(uuid, public.org_role[]) from public, anon;
grant execute on function public.is_org_member(uuid) to authenticated, service_role;
grant execute on function public.has_org_role(uuid, public.org_role[]) to authenticated, service_role;

-- -----------------------------------------------------------------------------
-- Subscriptions (one per organization; written only by billing webhooks)
-- -----------------------------------------------------------------------------
create table public.subscriptions (
  id                       uuid primary key default gen_random_uuid(),
  organization_id          uuid not null unique references public.organizations (id) on delete cascade,
  plan                     public.subscription_plan not null default 'free',
  status                   public.subscription_status not null default 'active',
  provider                 text,
  provider_customer_id     text,
  provider_subscription_id text unique,
  current_period_end       timestamptz,
  created_at               timestamptz not null default now(),
  updated_at               timestamptz not null default now()
);

-- -----------------------------------------------------------------------------
-- New user bootstrap: profile + personal organization + owner membership + free plan
-- -----------------------------------------------------------------------------
create function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  new_org_id uuid;
begin
  insert into public.organizations (name, is_personal, created_by)
  values (
    coalesce(nullif(split_part(new.email, '@', 1), ''), 'Personal') || '''s workspace',
    true,
    new.id
  )
  returning id into new_org_id;

  insert into public.organization_members (organization_id, user_id, role)
  values (new_org_id, new.id, 'owner');

  insert into public.profiles (id, display_name, default_organization_id)
  values (new.id, nullif(new.raw_user_meta_data ->> 'full_name', ''), new_org_id);

  insert into public.subscriptions (organization_id) values (new_org_id);

  return new;
end;
$$;

create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- -----------------------------------------------------------------------------
-- YouTube connections (OAuth). Public part + service-role-only secrets.
-- -----------------------------------------------------------------------------
create table public.youtube_connections (
  id               uuid primary key default gen_random_uuid(),
  organization_id  uuid not null references public.organizations (id) on delete cascade,
  connected_by     uuid references auth.users (id) on delete set null,
  google_subject   text not null,
  channel_id       text not null,
  channel_title    text,
  scopes           text[] not null default '{}',
  status           public.youtube_connection_status not null default 'active',
  last_synced_at   timestamptz,
  last_error       text,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique (organization_id, channel_id)
);

create table public.youtube_connection_secrets (
  connection_id            uuid primary key references public.youtube_connections (id) on delete cascade,
  -- Application-level AES-256-GCM ciphertext (nonce || ciphertext || tag),
  -- encrypted with TOKEN_ENCRYPTION_KEY, which never reaches the database.
  encrypted_refresh_token  bytea not null,
  encrypted_access_token   bytea,
  access_token_expires_at  timestamptz,
  key_version              smallint not null default 1,
  created_at               timestamptz not null default now(),
  updated_at               timestamptz not null default now()
);

-- -----------------------------------------------------------------------------
-- Projects
-- -----------------------------------------------------------------------------
create table public.projects (
  id                    uuid primary key default gen_random_uuid(),
  organization_id       uuid not null references public.organizations (id) on delete cascade,
  created_by            uuid references auth.users (id) on delete set null,
  title                 text not null check (char_length(title) between 1 and 120),
  status                public.project_status not null default 'awaiting_source',
  youtube_video_id      text check (youtube_video_id ~ '^[A-Za-z0-9_-]{11}$'),
  -- Validated snapshot from the YouTube Data API (title, channel, duration...).
  youtube_metadata      jsonb,
  metadata_fetched_at   timestamptz,
  -- Set when the video belongs to a connected channel; enables retention analytics.
  youtube_connection_id uuid references public.youtube_connections (id) on delete set null,
  created_at            timestamptz not null default now(),
  updated_at            timestamptz not null default now(),
  unique (id, organization_id)
);
create index projects_org_created_idx on public.projects (organization_id, created_at desc);
create index projects_youtube_video_id_idx on public.projects (youtube_video_id);
create index projects_youtube_connection_id_idx on public.projects (youtube_connection_id);

-- -----------------------------------------------------------------------------
-- Authorised source videos (uploaded or licensed files; never downloaded from YouTube)
-- -----------------------------------------------------------------------------
create table public.source_videos (
  id                 uuid primary key default gen_random_uuid(),
  organization_id    uuid not null,
  project_id         uuid not null,
  uploaded_by        uuid references auth.users (id) on delete set null,
  status             public.source_video_status not null default 'pending_upload',
  storage_bucket     text not null default 'source-videos',
  storage_path       text not null,
  original_filename  text check (char_length(original_filename) <= 255),
  mime_type          text,
  size_bytes         bigint check (size_bytes >= 0),
  sha256             text check (sha256 ~ '^[a-f0-9]{64}$'),
  duration_seconds   numeric(10, 3) check (duration_seconds >= 0),
  width              integer check (width > 0),
  height             integer check (height > 0),
  fps                numeric(6, 3) check (fps > 0),
  video_codec        text,
  audio_codec        text,
  -- Rights attestation: required before any audiovisual analysis.
  rights_basis       public.rights_basis not null,
  rights_attested_at timestamptz not null default now(),
  rights_attested_by uuid references auth.users (id) on delete set null,
  error_message      text,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  unique (id, organization_id),
  unique (storage_bucket, storage_path),
  foreign key (project_id, organization_id)
    references public.projects (id, organization_id) on delete cascade
);
create index source_videos_project_idx on public.source_videos (project_id);
create index source_videos_org_idx on public.source_videos (organization_id);

-- -----------------------------------------------------------------------------
-- Processing jobs (source of truth for job state; Redis only carries the queue)
-- -----------------------------------------------------------------------------
create table public.processing_jobs (
  id               uuid primary key default gen_random_uuid(),
  organization_id  uuid not null references public.organizations (id) on delete cascade,
  project_id       uuid,
  source_video_id  uuid references public.source_videos (id) on delete set null,
  created_by       uuid references auth.users (id) on delete set null,
  type             public.job_type not null,
  status           public.job_status not null default 'queued',
  progress         smallint not null default 0 check (progress between 0 and 100),
  stage            text,
  attempts         smallint not null default 0 check (attempts >= 0),
  max_attempts     smallint not null default 3 check (max_attempts between 1 and 10),
  idempotency_key  text not null check (char_length(idempotency_key) between 1 and 200),
  payload          jsonb not null default '{}'::jsonb,
  result           jsonb,
  error_code       text,
  error_message    text,
  queued_at        timestamptz not null default now(),
  started_at       timestamptz,
  finished_at      timestamptz,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique (organization_id, idempotency_key),
  foreign key (project_id, organization_id)
    references public.projects (id, organization_id) on delete cascade
);
create index processing_jobs_project_idx on public.processing_jobs (project_id, created_at desc);
create index processing_jobs_org_idx on public.processing_jobs (organization_id, created_at desc);
create index processing_jobs_active_idx on public.processing_jobs (status)
  where status in ('queued', 'running');
create index processing_jobs_source_video_idx on public.processing_jobs (source_video_id);

-- -----------------------------------------------------------------------------
-- Signals: availability of each scoring input per project
-- -----------------------------------------------------------------------------
create table public.video_signals (
  id               uuid primary key default gen_random_uuid(),
  organization_id  uuid not null,
  project_id       uuid not null,
  source_video_id  uuid references public.source_videos (id) on delete set null,
  job_id           uuid references public.processing_jobs (id) on delete set null,
  signal_type      public.signal_type not null,
  availability     public.signal_availability not null,
  provider         text not null,
  -- Required whenever the signal is not available, so the UI can explain why.
  reason           text,
  summary          jsonb not null default '{}'::jsonb,
  computed_at      timestamptz not null default now(),
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique (project_id, signal_type, provider),
  check (availability = 'available' or reason is not null),
  foreign key (project_id, organization_id)
    references public.projects (id, organization_id) on delete cascade
);
create index video_signals_org_idx on public.video_signals (organization_id);
create index video_signals_source_video_idx on public.video_signals (source_video_id);
create index video_signals_job_idx on public.video_signals (job_id);

-- -----------------------------------------------------------------------------
-- Retention points from the YouTube Analytics API (own channel only)
-- -----------------------------------------------------------------------------
create table public.retention_points (
  id                              uuid primary key default gen_random_uuid(),
  organization_id                 uuid not null,
  project_id                      uuid not null,
  youtube_video_id                text not null check (youtube_video_id ~ '^[A-Za-z0-9_-]{11}$'),
  -- elapsedVideoTimeRatio dimension, 0..1
  elapsed_ratio                   numeric(7, 6) not null check (elapsed_ratio between 0 and 1),
  -- Derived: elapsed_ratio * video duration
  timestamp_seconds               numeric(10, 3) not null check (timestamp_seconds >= 0),
  -- audienceWatchRatio can exceed 1 when segments are rewatched.
  audience_watch_ratio            numeric(10, 6) not null check (audience_watch_ratio >= 0),
  relative_retention_performance  numeric(7, 6) check (relative_retention_performance between 0 and 1),
  fetched_at                      timestamptz not null default now(),
  created_at                      timestamptz not null default now(),
  updated_at                      timestamptz not null default now(),
  unique (project_id, elapsed_ratio),
  foreign key (project_id, organization_id)
    references public.projects (id, organization_id) on delete cascade
);
create index retention_points_org_idx on public.retention_points (organization_id);

-- -----------------------------------------------------------------------------
-- Highlight candidates and their per-signal scores
-- -----------------------------------------------------------------------------
create table public.highlight_candidates (
  id               uuid primary key default gen_random_uuid(),
  organization_id  uuid not null,
  project_id       uuid not null,
  source_video_id  uuid references public.source_videos (id) on delete set null,
  job_id           uuid references public.processing_jobs (id) on delete set null,
  start_seconds    numeric(10, 3) not null check (start_seconds >= 0),
  end_seconds      numeric(10, 3) not null,
  category         public.highlight_category not null default 'other',
  title            text check (char_length(title) <= 200),
  confidence       numeric(4, 3) check (confidence between 0 and 1),
  evidence         jsonb not null default '[]'::jsonb,
  detector         text not null,
  review_status    public.review_status not null default 'pending',
  reviewed_by      uuid references auth.users (id) on delete set null,
  reviewed_at      timestamptz,
  -- Final score is stored separately from the per-signal scores
  -- (highlight_scores) together with the weights used, so a score can be
  -- explained after the weights change.
  final_score      numeric(5, 4) check (final_score between 0 and 1),
  score_coverage   numeric(5, 4) check (score_coverage between 0 and 1),
  scoring_version  text,
  scoring_weights  jsonb,
  scored_at        timestamptz,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique (id, organization_id),
  check (end_seconds > start_seconds),
  foreign key (project_id, organization_id)
    references public.projects (id, organization_id) on delete cascade
);
create index highlight_candidates_project_score_idx
  on public.highlight_candidates (project_id, final_score desc nulls last);
create index highlight_candidates_org_idx on public.highlight_candidates (organization_id);
create index highlight_candidates_source_video_idx on public.highlight_candidates (source_video_id);
create index highlight_candidates_job_idx on public.highlight_candidates (job_id);

create table public.highlight_scores (
  id               uuid primary key default gen_random_uuid(),
  organization_id  uuid not null,
  candidate_id     uuid not null,
  signal_type      public.signal_type not null,
  availability     public.signal_availability not null,
  -- Null when the signal is unavailable; never coerced to 0.
  score            numeric(5, 4) check (score between 0 and 1),
  weight           numeric(6, 5) not null check (weight >= 0),
  effective_weight numeric(6, 5) not null check (effective_weight between 0 and 1),
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique (candidate_id, signal_type),
  check ((availability = 'available') = (score is not null)),
  foreign key (candidate_id, organization_id)
    references public.highlight_candidates (id, organization_id) on delete cascade
);
create index highlight_scores_org_idx on public.highlight_scores (organization_id);

-- -----------------------------------------------------------------------------
-- Caption templates (system presets have organization_id = null)
-- -----------------------------------------------------------------------------
create table public.caption_templates (
  id               uuid primary key default gen_random_uuid(),
  organization_id  uuid references public.organizations (id) on delete cascade,
  key              text not null check (key ~ '^[a-z0-9-]{1,60}$'),
  name             text not null check (char_length(name) between 1 and 80),
  description      text,
  is_system        boolean generated always as (organization_id is null) stored,
  style            jsonb not null,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique nulls not distinct (organization_id, key)
);

-- -----------------------------------------------------------------------------
-- Clips
-- -----------------------------------------------------------------------------
create table public.clips (
  id                   uuid primary key default gen_random_uuid(),
  organization_id      uuid not null,
  project_id           uuid not null,
  candidate_id         uuid references public.highlight_candidates (id) on delete set null,
  source_video_id      uuid references public.source_videos (id) on delete set null,
  created_by           uuid references auth.users (id) on delete set null,
  title                text not null check (char_length(title) between 1 and 120),
  start_seconds        numeric(10, 3) not null check (start_seconds >= 0),
  end_seconds          numeric(10, 3) not null,
  target_duration      smallint not null check (target_duration in (15, 30, 45, 60)),
  status               public.clip_status not null default 'draft',
  caption_template_id  uuid references public.caption_templates (id) on delete set null,
  -- Per-clip overrides on top of the template style.
  caption_style        jsonb not null default '{}'::jsonb,
  -- 9:16 crop window, e.g. {"centerX": 0.5}.
  crop                 jsonb not null default '{}'::jsonb,
  output_width         smallint not null default 1080 check (output_width = 1080),
  output_height        smallint not null default 1920 check (output_height = 1920),
  output_fps           smallint check (output_fps in (30, 60)),
  storage_path         text,
  thumbnail_path       text,
  render_job_id        uuid references public.processing_jobs (id) on delete set null,
  error_message        text,
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now(),
  unique (id, organization_id),
  check (end_seconds > start_seconds),
  -- Allow a small tolerance over the 60 s maximum for keyframe alignment.
  check (end_seconds - start_seconds <= 61),
  foreign key (project_id, organization_id)
    references public.projects (id, organization_id) on delete cascade
);
create index clips_project_idx on public.clips (project_id, created_at desc);
create index clips_org_idx on public.clips (organization_id, created_at desc);
create index clips_candidate_idx on public.clips (candidate_id);
create index clips_source_video_idx on public.clips (source_video_id);
create index clips_caption_template_idx on public.clips (caption_template_id);
create index clips_render_job_idx on public.clips (render_job_id);

-- -----------------------------------------------------------------------------
-- Captions (segments with optional word-level timing, relative to clip start)
-- -----------------------------------------------------------------------------
create table public.captions (
  id               uuid primary key default gen_random_uuid(),
  organization_id  uuid not null,
  clip_id          uuid not null,
  segment_index    integer not null check (segment_index >= 0),
  start_seconds    numeric(8, 3) not null check (start_seconds >= 0),
  end_seconds      numeric(8, 3) not null,
  text             text not null check (char_length(text) <= 500),
  -- [{"word": "no", "start": 0.12, "end": 0.30}, ...]
  words            jsonb not null default '[]'::jsonb,
  source           text not null default 'transcription' check (source in ('transcription', 'manual')),
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique (clip_id, segment_index),
  check (end_seconds > start_seconds),
  foreign key (clip_id, organization_id)
    references public.clips (id, organization_id) on delete cascade
);
create index captions_org_idx on public.captions (organization_id);

-- -----------------------------------------------------------------------------
-- Exports
-- -----------------------------------------------------------------------------
create table public.exports (
  id               uuid primary key default gen_random_uuid(),
  organization_id  uuid not null,
  project_id       uuid not null,
  requested_by     uuid references auth.users (id) on delete set null,
  kind             public.export_kind not null,
  status           public.export_status not null default 'queued',
  storage_path     text,
  size_bytes       bigint check (size_bytes >= 0),
  expires_at       timestamptz,
  job_id           uuid references public.processing_jobs (id) on delete set null,
  error_message    text,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique (id, organization_id),
  foreign key (project_id, organization_id)
    references public.projects (id, organization_id) on delete cascade
);
create index exports_project_idx on public.exports (project_id, created_at desc);
create index exports_org_idx on public.exports (organization_id);
create index exports_job_idx on public.exports (job_id);

create table public.export_items (
  id               uuid primary key default gen_random_uuid(),
  organization_id  uuid not null,
  export_id        uuid not null,
  clip_id          uuid not null,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique (export_id, clip_id),
  foreign key (export_id, organization_id)
    references public.exports (id, organization_id) on delete cascade,
  foreign key (clip_id, organization_id)
    references public.clips (id, organization_id) on delete cascade
);
create index export_items_clip_idx on public.export_items (clip_id);
create index export_items_org_idx on public.export_items (organization_id);

-- -----------------------------------------------------------------------------
-- updated_at triggers
-- -----------------------------------------------------------------------------
do $$
declare
  t text;
begin
  foreach t in array array[
    'organizations', 'organization_members', 'profiles', 'subscriptions',
    'youtube_connections', 'youtube_connection_secrets', 'projects', 'source_videos',
    'processing_jobs', 'video_signals', 'retention_points', 'highlight_candidates',
    'highlight_scores', 'caption_templates', 'clips', 'captions', 'exports', 'export_items'
  ]
  loop
    execute format(
      'create trigger set_updated_at before update on public.%I
         for each row execute function public.set_updated_at()', t);
  end loop;
end;
$$;

-- =============================================================================
-- Privileges
-- =============================================================================
-- Supabase grants ALL on public tables to anon and authenticated by default.
-- Start from nothing and grant back only what each table needs; RLS then
-- filters rows. anon gets no table access at all.
do $$
declare
  t text;
begin
  foreach t in array array[
    'organizations', 'organization_members', 'profiles', 'subscriptions',
    'youtube_connections', 'youtube_connection_secrets', 'projects', 'source_videos',
    'processing_jobs', 'video_signals', 'retention_points', 'highlight_candidates',
    'highlight_scores', 'caption_templates', 'clips', 'captions', 'exports', 'export_items'
  ]
  loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from anon, authenticated', t);
  end loop;
end;
$$;

-- Read access (rows still filtered by RLS). Secrets are deliberately absent.
grant select on
  public.organizations, public.organization_members, public.profiles, public.subscriptions,
  public.youtube_connections, public.projects, public.source_videos, public.processing_jobs,
  public.video_signals, public.retention_points, public.highlight_candidates,
  public.highlight_scores, public.caption_templates, public.clips, public.captions,
  public.exports, public.export_items
to authenticated;

-- Writable columns per table.
grant update (name) on public.organizations to authenticated;
grant update (display_name, avatar_url, default_organization_id) on public.profiles to authenticated;

grant insert (organization_id, created_by, title, youtube_video_id, status) on public.projects to authenticated;
grant update (title, status) on public.projects to authenticated;
grant delete on public.projects to authenticated;

grant insert (organization_id, project_id, uploaded_by, storage_bucket, storage_path,
              original_filename, mime_type, size_bytes, rights_basis, rights_attested_by)
  on public.source_videos to authenticated;

grant insert (organization_id, project_id, source_video_id, created_by, type,
              idempotency_key, payload, max_attempts)
  on public.processing_jobs to authenticated;

grant update (review_status, reviewed_by, reviewed_at) on public.highlight_candidates to authenticated;

grant insert (organization_id, key, name, description, style) on public.caption_templates to authenticated;
grant update (name, description, style) on public.caption_templates to authenticated;
grant delete on public.caption_templates to authenticated;

grant insert (organization_id, project_id, candidate_id, source_video_id, created_by, title,
              start_seconds, end_seconds, target_duration, caption_template_id, caption_style,
              crop, output_fps)
  on public.clips to authenticated;
grant update (title, start_seconds, end_seconds, target_duration, caption_template_id,
              caption_style, crop, output_fps)
  on public.clips to authenticated;
grant delete on public.clips to authenticated;

grant insert, update, delete on public.captions to authenticated;

grant insert (organization_id, project_id, requested_by, kind) on public.exports to authenticated;
grant insert (organization_id, export_id, clip_id) on public.export_items to authenticated;

-- =============================================================================
-- Row Level Security policies
-- =============================================================================

-- organizations ---------------------------------------------------------------
create policy "members can read their organizations"
  on public.organizations for select to authenticated
  using (public.is_org_member(id));

create policy "owners and admins can rename organizations"
  on public.organizations for update to authenticated
  using (public.has_org_role(id, array['owner', 'admin']::public.org_role[]))
  with check (public.has_org_role(id, array['owner', 'admin']::public.org_role[]));

-- organization_members (management flows arrive with team support) -----------
create policy "members can read membership of their organizations"
  on public.organization_members for select to authenticated
  using (public.is_org_member(organization_id));

-- profiles ---------------------------------------------------------------------
create policy "users can read their own profile"
  on public.profiles for select to authenticated
  using (id = (select auth.uid()));

create policy "users can update their own profile"
  on public.profiles for update to authenticated
  using (id = (select auth.uid()))
  with check (
    id = (select auth.uid())
    and (default_organization_id is null or public.is_org_member(default_organization_id))
  );

-- subscriptions ---------------------------------------------------------------
create policy "members can read their organization's subscription"
  on public.subscriptions for select to authenticated
  using (public.is_org_member(organization_id));

-- youtube_connections (written by the server with the service role) ------------
create policy "members can read youtube connections"
  on public.youtube_connections for select to authenticated
  using (public.is_org_member(organization_id));

-- youtube_connection_secrets: RLS enabled, no policies => service role only.

-- projects ---------------------------------------------------------------------
create policy "members can read projects"
  on public.projects for select to authenticated
  using (public.is_org_member(organization_id));

create policy "members can create projects"
  on public.projects for insert to authenticated
  with check (
    public.is_org_member(organization_id)
    and created_by = (select auth.uid())
    and status in ('draft', 'awaiting_source')
  );

create policy "members can update projects"
  on public.projects for update to authenticated
  using (public.is_org_member(organization_id))
  with check (
    public.is_org_member(organization_id)
    -- Users may only archive/unarchive; pipeline states are set by the worker.
    and status in ('draft', 'awaiting_source', 'archived')
  );

create policy "creators, owners and admins can delete projects"
  on public.projects for delete to authenticated
  using (
    created_by = (select auth.uid())
    or public.has_org_role(organization_id, array['owner', 'admin']::public.org_role[])
  );

-- source_videos ----------------------------------------------------------------
create policy "members can read source videos"
  on public.source_videos for select to authenticated
  using (public.is_org_member(organization_id));

create policy "members can register an attested source video"
  on public.source_videos for insert to authenticated
  with check (
    public.is_org_member(organization_id)
    and uploaded_by = (select auth.uid())
    and rights_attested_by = (select auth.uid())
    and storage_bucket = 'source-videos'
    -- Uploads must live under the organization's folder.
    and split_part(storage_path, '/', 1) = organization_id::text
  );

-- processing_jobs --------------------------------------------------------------
create policy "members can read jobs"
  on public.processing_jobs for select to authenticated
  using (public.is_org_member(organization_id));

create policy "members can queue jobs"
  on public.processing_jobs for insert to authenticated
  with check (
    public.is_org_member(organization_id)
    and created_by = (select auth.uid())
  );

-- Pipeline output: read-only for members --------------------------------------
create policy "members can read video signals"
  on public.video_signals for select to authenticated
  using (public.is_org_member(organization_id));

create policy "members can read retention points"
  on public.retention_points for select to authenticated
  using (public.is_org_member(organization_id));

create policy "members can read highlight scores"
  on public.highlight_scores for select to authenticated
  using (public.is_org_member(organization_id));

-- highlight_candidates ---------------------------------------------------------
create policy "members can read highlight candidates"
  on public.highlight_candidates for select to authenticated
  using (public.is_org_member(organization_id));

create policy "members can review highlight candidates"
  on public.highlight_candidates for update to authenticated
  using (public.is_org_member(organization_id))
  with check (
    public.is_org_member(organization_id)
    and (reviewed_by is null or reviewed_by = (select auth.uid()))
  );

-- caption_templates ------------------------------------------------------------
create policy "members can read system and organization templates"
  on public.caption_templates for select to authenticated
  using (organization_id is null or public.is_org_member(organization_id));

create policy "members can create organization templates"
  on public.caption_templates for insert to authenticated
  with check (organization_id is not null and public.is_org_member(organization_id));

create policy "members can update organization templates"
  on public.caption_templates for update to authenticated
  using (organization_id is not null and public.is_org_member(organization_id))
  with check (organization_id is not null and public.is_org_member(organization_id));

create policy "members can delete organization templates"
  on public.caption_templates for delete to authenticated
  using (organization_id is not null and public.is_org_member(organization_id));

-- clips ------------------------------------------------------------------------
create policy "members can read clips"
  on public.clips for select to authenticated
  using (public.is_org_member(organization_id));

create policy "members can create clips"
  on public.clips for insert to authenticated
  with check (public.is_org_member(organization_id) and created_by = (select auth.uid()));

create policy "members can edit clips"
  on public.clips for update to authenticated
  using (public.is_org_member(organization_id))
  with check (public.is_org_member(organization_id));

create policy "members can delete clips"
  on public.clips for delete to authenticated
  using (public.is_org_member(organization_id));

-- captions ---------------------------------------------------------------------
create policy "members can read captions"
  on public.captions for select to authenticated
  using (public.is_org_member(organization_id));

create policy "members can create captions"
  on public.captions for insert to authenticated
  with check (public.is_org_member(organization_id));

create policy "members can edit captions"
  on public.captions for update to authenticated
  using (public.is_org_member(organization_id))
  with check (public.is_org_member(organization_id));

create policy "members can delete captions"
  on public.captions for delete to authenticated
  using (public.is_org_member(organization_id));

-- exports ----------------------------------------------------------------------
create policy "members can read exports"
  on public.exports for select to authenticated
  using (public.is_org_member(organization_id));

create policy "members can request exports"
  on public.exports for insert to authenticated
  with check (public.is_org_member(organization_id) and requested_by = (select auth.uid()));

create policy "members can read export items"
  on public.export_items for select to authenticated
  using (public.is_org_member(organization_id));

create policy "members can add export items"
  on public.export_items for insert to authenticated
  with check (public.is_org_member(organization_id));
