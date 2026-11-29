-- =============================================================================
-- Per-caption voiceover switch
-- =============================================================================
-- The voiceover reads only the captions marked here. Captions transcribed from the
-- video's own speech default to false (the game or streamer is already speaking them);
-- captions the user types are saved as true by the editor.
-- =============================================================================
alter table public.captions
  add column voiceover boolean not null default false;

comment on column public.captions.voiceover is
  'True when the voiceover should speak this caption. Transcribed captions default to false.';
