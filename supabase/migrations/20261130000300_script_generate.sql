-- AI voiceover scripts: the worker drafts lines for a short; the editor shows them for review.
-- Nothing is written to captions until the creator inserts the draft.
alter type public.job_type add value if not exists 'script_generate';
