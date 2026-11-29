-- A ZIP export may hold shorts from several projects of the same workspace (the Generated
-- Clips page lists every project). project_id is set when all shorts come from one project.
-- The composite foreign key is skipped when project_id is null (MATCH SIMPLE), and
-- export_items still requires every clip to be in the export's organization.
alter table public.exports alter column project_id drop not null;
