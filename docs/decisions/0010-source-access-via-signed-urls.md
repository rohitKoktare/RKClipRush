# ADR 0010: Source videos are read over signed URLs, not downloaded

**Status:** Accepted (2026-11-29)

**Context.** Stream recordings are multi-GB. Every short only needs a few seconds of one, and several shorts are made from the same file. Copying the whole file to the worker for every job would be slow, expensive and fill the disk.

**Decision.** The worker asks Supabase Storage for a short-lived signed URL and passes it to FFmpeg/FFprobe, which read it with HTTP range requests and fetch only what they need. FFmpeg runs with a protocol whitelist. Only the worker holds the service-role key; users never receive source URLs except for their own preview, via a signed URL created under row-level security.

**Consequences.** Clip jobs are fast regardless of source size and need almost no temp disk. Seeking over HTTP is quickest with `faststart` MP4s (the index at the start of the file); other layouts work but are slower. The storage service must support range requests (Supabase and S3-compatible stores do). Signed URLs expire after four hours, so a single job must finish within that time.
