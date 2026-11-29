# ADR 0005: No YouTube media download; unavailable signals stay unavailable

**Status:** Accepted (2026-11-28)

**Context.** YouTube's Terms forbid downloading content except through features YouTube provides. The public Data API does not expose 'Most Replayed' timestamps. Retention analytics are only available for the authenticated owner's videos.

**Decision.** Use the Data API v3 for metadata, the official embed for preview, and the Analytics API (OAuth, read-only scopes) for own-channel retention. Audiovisual analysis runs only on uploaded files with a recorded rights attestation. When a signal cannot be obtained legitimately it is stored as `unavailable` with a reason; nothing is scraped or guessed.

**Consequences.** Other creators' videos get weaker ranking (no replay or retention signals). Scoring re-normalises around the gap (ADR 0006), and the UI explains why.
