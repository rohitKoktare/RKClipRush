-- =============================================================================
-- Audio for shorts: background music library and per-short audio mix
-- =============================================================================
-- audio_tracks   Music the workspace uploaded (MP3, WAV, M4A, OGG). Shared by all
--                projects in the organization. Like source videos, the uploader
--                attests they have the rights to use the track.
-- clips.audio    The short's mix: game audio volume, an optional music track
--                (which part of the song, volume, fade) and an optional spoken
--                voiceover of the captions. Validated by the app (Zod) and the
--                worker (pydantic); stored as jsonb like caption_style and crop.
--
-- Storage path: audio-tracks/{organization_id}/audio/{file}
-- =============================================================================

create table public.audio_tracks (
  id                 uuid primary key default gen_random_uuid(),
  organization_id    uuid not null references public.organizations (id) on delete cascade,
  uploaded_by        uuid references auth.users (id) on delete set null,
  title              text not null check (char_length(title) between 1 and 120),
  storage_bucket     text not null default 'audio-tracks' check (storage_bucket = 'audio-tracks'),
  storage_path       text not null,
  mime_type          text,
  size_bytes         bigint check (size_bytes >= 0),
  -- Read by the browser when the file is chosen; the worker re-checks at render time.
  duration_seconds   numeric(10, 3) not null check (duration_seconds > 0 and duration_seconds <= 3600),
  rights_basis       public.rights_basis not null,
  rights_attested_at timestamptz not null default now(),
  rights_attested_by uuid references auth.users (id) on delete set null,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  unique (id, organization_id),
  unique (storage_bucket, storage_path)
);
create index audio_tracks_org_idx on public.audio_tracks (organization_id, created_at desc);

create trigger set_updated_at before update on public.audio_tracks
  for each row execute function public.set_updated_at();

alter table public.audio_tracks enable row level security;
revoke all on public.audio_tracks from anon, authenticated;
grant select, delete on public.audio_tracks to authenticated;
grant insert (organization_id, uploaded_by, title, storage_path, mime_type, size_bytes,
              duration_seconds, rights_basis, rights_attested_by)
  on public.audio_tracks to authenticated;
grant update (title) on public.audio_tracks to authenticated;

create policy "members can read audio tracks"
  on public.audio_tracks for select to authenticated
  using (public.is_org_member(organization_id));

create policy "members can add an attested audio track"
  on public.audio_tracks for insert to authenticated
  with check (
    public.is_org_member(organization_id)
    and uploaded_by = (select auth.uid())
    and rights_attested_by = (select auth.uid())
    and split_part(storage_path, '/', 1) = organization_id::text
  );

create policy "members can rename audio tracks"
  on public.audio_tracks for update to authenticated
  using (public.is_org_member(organization_id))
  with check (public.is_org_member(organization_id));

create policy "members can delete audio tracks"
  on public.audio_tracks for delete to authenticated
  using (public.is_org_member(organization_id));

-- Per-short audio mix. Users may edit it like caption_style and crop.
alter table public.clips
  add column audio jsonb not null default '{}'::jsonb;
grant update (audio) on public.clips to authenticated;

comment on column public.clips.audio is
  'Audio mix: {originalVolume, music: {trackId, startAt, volume, fadeOut} | null, '
  'voiceover: {enabled, voice, speed, volume, duck}}. Missing keys use defaults.';

-- Storage: private bucket for music. Members upload, read and delete their organization's files.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values
  ('audio-tracks', 'audio-tracks', false, 104857600, -- 100 MiB
    array['audio/mpeg', 'audio/wav', 'audio/x-wav', 'audio/wave', 'audio/mp4', 'audio/x-m4a', 'audio/aac', 'audio/ogg'])
on conflict (id) do nothing;

create policy "members can read their organization's audio"
  on storage.objects for select to authenticated
  using (bucket_id = 'audio-tracks' and public.storage_path_is_member(name));

create policy "members can upload audio"
  on storage.objects for insert to authenticated
  with check (bucket_id = 'audio-tracks' and public.storage_path_is_member(name));

create policy "members can delete their audio"
  on storage.objects for delete to authenticated
  using (bucket_id = 'audio-tracks' and public.storage_path_is_member(name));
