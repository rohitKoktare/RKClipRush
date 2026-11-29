-- =============================================================================
-- Storage buckets and policies
-- =============================================================================
-- Object path convention:  {organization_id}/{project_id}/{filename}
--
--   source-videos  authorised uploads. Members may upload and read.
--   clip-renders   rendered MP4s and thumbnails. Written by the worker only.
--   exports        ZIP bundles. Written by the worker only.
--
-- All buckets are private; the app serves files through short-lived signed URLs.
--
-- IMPORTANT: Supabase Free limits a single upload to 50 MB (Pro: configurable,
-- up to 500 GB with resumable/TUS uploads). Multi-hour livestream files are
-- several GB, so production uploads need either Supabase Pro or the
-- S3-compatible storage adapter (e.g. Cloudflare R2). See docs/ARCHITECTURE.md.
-- The limits below are what the bucket allows; the project plan can cap lower.
-- =============================================================================

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values
  ('source-videos', 'source-videos', false, 53687091200, -- 50 GiB
    array['video/mp4', 'video/quicktime', 'video/x-matroska', 'video/webm']),
  ('clip-renders', 'clip-renders', false, 524288000, -- 500 MiB
    array['video/mp4', 'image/jpeg', 'image/png', 'image/webp']),
  ('exports', 'exports', false, 5368709120, -- 5 GiB
    array['application/zip', 'video/mp4'])
on conflict (id) do nothing;

-- True when the first path segment is an organization the caller belongs to.
-- Non-UUID segments return false instead of raising a cast error.
create function public.storage_path_is_member(object_name text)
returns boolean
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  org_segment text := split_part(object_name, '/', 1);
begin
  if org_segment !~ '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$' then
    return false;
  end if;
  return public.is_org_member(org_segment::uuid);
end;
$$;

revoke execute on function public.storage_path_is_member(text) from public, anon;
grant execute on function public.storage_path_is_member(text) to authenticated, service_role;

create policy "members can read their organization's files"
  on storage.objects for select to authenticated
  using (
    bucket_id in ('source-videos', 'clip-renders', 'exports')
    and public.storage_path_is_member(name)
  );

create policy "members can upload source videos"
  on storage.objects for insert to authenticated
  with check (
    bucket_id = 'source-videos'
    and public.storage_path_is_member(name)
  );

create policy "members can delete their source videos"
  on storage.objects for delete to authenticated
  using (
    bucket_id = 'source-videos'
    and public.storage_path_is_member(name)
  );
