# ADR 0010: Source videos are cached locally for processing

**Status:** Accepted (2026-11-29), amended the same day after measuring. The first version of this ADR chose to read sources over signed URLs and never copy them; that was reversed (see Amendment).

**Context.** Stream recordings are multi-GB. Every short only needs a few seconds of one, and several shorts are made from the same file. Copying the whole file to the worker for every job would be slow, expensive and fill the disk.

**Decision.** The worker asks Supabase Storage for a short-lived signed URL and passes it to FFmpeg/FFprobe, which read it with HTTP range requests and fetch only what they need. FFmpeg runs with a protocol whitelist. Only the worker holds the service-role key; users never receive source URLs except for their own preview, via a signed URL created under row-level security.

**Consequences.** Clip jobs are fast regardless of source size and need almost no temp disk. Seeking over HTTP is quickest with `faststart` MP4s (the index at the start of the file); other layouts work but are slower. The storage service must support range requests (Supabase and S3-compatible stores do). Signed URLs expire after four hours, so a single job must finish within that time.

## Amendment: local cache instead of HTTP reads

**What we found.** On a real 148 MB MP4, FFmpeg took about 75 to 80 seconds to extract 30 seconds of audio over HTTP, and `-multiple_requests 1` did not help. From a local copy the same step took 0.1 seconds, and fetching the whole file took 1.3 seconds.

**Decision.** The worker keeps a size-limited local cache of sources (`SourceCache`): fetched once on first use, reused by every short, least recently used evicted, downloads size-verified and atomic. A file larger than the whole cache is read over a signed URL as a slow fallback.

**Consequences.** Short jobs take seconds (a render with speech detection measured 16 to 19 s). The worker needs disk for the cache, and the first short from a new source pays a one-time fetch that grows with file size. Hosting plans with small disks should lower `SOURCE_CACHE_MAX_GB` or use a larger volume. Resumable uploads and the S3/R2 adapter remain open items for multi-GB files.
