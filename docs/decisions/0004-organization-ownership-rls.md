# ADR 0004: Organization-scoped ownership enforced by RLS and composite FKs

**Status:** Accepted (2026-11-28)

**Context.** The product starts single-user but must become multi-user SaaS without a data migration.

**Decision.** Every business row has `organization_id`. Each user gets a personal organization on sign-up. RLS uses `is_org_member()`. Composite FKs `(parent_id, organization_id)` stop cross-tenant references. Default Supabase grants are revoked and per-column grants added so users cannot forge pipeline state. OAuth secrets live in a separate table readable only by the service role.

**Consequences.** Teams are just more memberships. Pipeline writes require the service-role key, which stays in the worker. Verified by `supabase/tests/verify_migrations.py`.
