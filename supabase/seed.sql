-- =============================================================================
-- Local development seed (runs after migrations on `supabase db reset`).
-- =============================================================================
-- Intentionally minimal. Product data such as the system caption presets lives
-- in migrations so it reaches every environment.
--
-- To get a working local account, sign in through the app with a magic link.
-- Local emails are captured by Mailpit at http://127.0.0.1:54324.
-- The on_auth_user_created trigger then creates your profile, personal
-- organization, owner membership and free subscription.
-- =============================================================================

select 1;
