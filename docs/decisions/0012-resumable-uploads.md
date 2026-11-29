# ADR 0012: Source videos are uploaded with resumable (TUS) uploads

**Status:** Accepted (2026-11-30)

**Context.** Source videos are hundreds of MB to several GB (the first real uploads were 275 MB and 444 MB). The first uploader sent the whole file in one HTTP request: a dropped connection or a closed tab meant starting again from zero, and nothing showed speed or time left.

**Decision.** The browser uploads source videos with the TUS resumable protocol, which Supabase Storage supports at `/storage/v1/upload/resumable`, using `tus-js-client` (pinned 4.3.1):

- 6 MB pieces (the chunk size Supabase requires); each confirmed piece is never sent again.
- Retries with back-off for about 5 minutes. Unlike tus's default, it keeps retrying while the browser reports it is offline, so the upload continues by itself when the network returns, and the `online` event reconnects immediately.
- A stall guard reconnects if no bytes are confirmed for 30 s, because a request on a dead connection can hang without failing (seen in testing) and tus retries only on failures.
- tus remembers unfinished uploads in localStorage (by file name, size and modification time). Choosing the same file again after a reload or closed tab offers **Continue upload** and resumes under the same storage path. Only uploads in the current project's folder are resumed.
- The access token is fetched before every request, so uploads longer than the token lifetime keep working.
- Pause and Resume buttons, speed and time left.

Music uploads stay single-request: they are capped at 100 MB and rarely large.

**Consequences.** Verified in a real browser with a 275 MB video: a 6 s network cut at 25% continued without a click, and a page reload at 35% resumed (not restarted) after choosing the file again. The hosted Supabase **Free plan still limits each file to 50 MB** whatever the protocol; resumable uploads remove the reliability problem, not the plan limit. Production needs Supabase Pro (configurable limit, resumable up to 500 GB) or the S3-compatible adapter (for example Cloudflare R2).
