-- =============================================================================
-- Public Video Discovery
-- =============================================================================
-- Discovery candidates come from public comment timestamps and chapters
-- (official YouTube Data API), without a video file. They reuse
-- highlight_candidates with detector = 'comment_timestamps' and carry their
-- own score breakdown in `discovery`. Written only by the worker (users have no
-- grant on this column), like every other scoring column.
-- =============================================================================

alter type public.job_type add value if not exists 'public_discovery';

alter table public.highlight_candidates
  add column discovery jsonb;

comment on column public.highlight_candidates.discovery is
  'Public Video Discovery details: method, counts, per-signal breakdown, weights. '
  'Audience interest from public comments, not proof of visual excitement.';
