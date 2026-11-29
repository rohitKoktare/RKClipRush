# Architecture decision records

| ADR | Decision |
|---|---|
| [0001](0001-monorepo-npm-workspaces.md) | Monorepo with npm workspaces |
| [0002](0002-redis-reliable-queue.md) | Small reliable Redis queue instead of RQ/Celery/BullMQ |
| [0003](0003-web-dispatches-via-worker-api.md) | The web app dispatches jobs through the worker API, not Redis |
| [0004](0004-organization-ownership-rls.md) | Organization-scoped ownership enforced by RLS and composite FKs |
| [0005](0005-youtube-compliance.md) | No YouTube media download; unavailable signals stay unavailable |
| [0006](0006-scoring-renormalised-weights.md) | Scoring with re-normalised weights; Python is the source of truth |
| [0007](0007-mock-data-separation.md) | Mock data only through the data access layer |
| [0008](0008-oauth-tokens-worker-only.md) | Google OAuth tokens are handled only by the worker |
| [0009](0009-public-discovery-from-comments.md) | Public Video Discovery from comment timestamps |
| [0010](0010-source-access-via-signed-urls.md) | Source videos are cached locally for processing (amended) |
| [0011](0011-audio-music-and-voiceover.md) | Background music and voiceover rendered by the worker with Piper |
| [0012](0012-resumable-uploads.md) | Source videos are uploaded with resumable (TUS) uploads |
| [0013](0013-highlights-from-sound-and-motion.md) | Find highlights in the video file from sound first, then motion around it |
| [0014](0014-ai-voiceover-scripts.md) | AI voiceover scripts are drafts from a pluggable provider, off by default |

New ADR: copy the format, use the next number, and never rewrite an accepted ADR. Supersede it with a new one instead.
