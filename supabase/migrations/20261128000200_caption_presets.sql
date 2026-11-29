-- =============================================================================
-- System caption presets (Module F)
-- =============================================================================
-- These are product data, not dev seed data, so they live in a migration and
-- reach every environment. Keep keys and styles in sync with
-- apps/web/src/lib/captions/presets.ts.
-- =============================================================================

insert into public.caption_templates (organization_id, key, name, description, style)
values
  (null, 'bold-pop', 'Bold Pop',
   'Heavy uppercase words that pop in one at a time. The classic gaming Shorts look.',
   '{"fontFamily":"Inter","fontSize":84,"fontWeight":900,"textColor":"#FFFFFF","highlightColor":"#FACC15","outlineColor":"#000000","outlineWidth":8,"position":"middle","uppercase":true,"animation":"pop","maxWordsPerLine":3}'::jsonb),
  (null, 'clean-subtitle', 'Clean Subtitle',
   'Understated sentence-case subtitles near the bottom. Works for commentary.',
   '{"fontFamily":"Inter","fontSize":56,"fontWeight":600,"textColor":"#FFFFFF","highlightColor":"#FFFFFF","outlineColor":"#000000","outlineWidth":4,"position":"bottom","uppercase":false,"animation":"none","maxWordsPerLine":6}'::jsonb),
  (null, 'neon-karaoke', 'Neon Karaoke',
   'Violet karaoke highlight that follows each spoken word.',
   '{"fontFamily":"Inter","fontSize":72,"fontWeight":800,"textColor":"#F5F3FF","highlightColor":"#A78BFA","outlineColor":"#1E1036","outlineWidth":6,"position":"top","uppercase":true,"animation":"karaoke","maxWordsPerLine":4}'::jsonb)
on conflict (organization_id, key) do update
  set name = excluded.name,
      description = excluded.description,
      style = excluded.style;
