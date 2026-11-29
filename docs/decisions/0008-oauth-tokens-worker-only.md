# ADR 0008: Google OAuth tokens are handled only by the worker

**Status:** Accepted (2026-11-28)

**Context.** Connecting a YouTube channel needs the Google client secret, a long-lived refresh token, an encryption key for storing it, and service-role database access to write the secrets table. The web app runs on Vercel and is the most exposed component.

**Decision.** The web app runs only the browser part of the flow. It builds the consent URL with a CSRF state and a PKCE challenge (kept in a 10-minute httpOnly cookie), checks the state on return, and passes the one-time code and verifier to the worker over the authenticated worker API. The worker exchanges the code, verifies the granted scopes, encrypts the refresh token with AES-256-GCM (with the connection id as associated data) and stores it in a table only the service role can read. Access tokens are never persisted.

**Consequences.** The web app holds only the public client id, so compromising it reveals no tokens or keys. The worker API must be reachable for connect/disconnect. Rotating `TOKEN_ENCRYPTION_KEY` currently forces users to reconnect; the `key_version` column exists for future rotation support.
