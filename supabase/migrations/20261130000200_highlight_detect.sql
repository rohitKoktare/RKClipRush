-- Highlight detection from the video file (loud audio and fast motion).
-- Candidates reuse highlight_candidates with detector = 'media_signals' and one
-- highlight_scores row per signal; unmeasured signals are stored as unavailable.
alter type public.job_type add value if not exists 'highlight_detect';
