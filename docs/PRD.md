# Product Requirements: ClipRush AI

## Vision

Gaming creators stream for hours, but short-form platforms reward 15–60 second vertical clips. Finding the best moments by hand takes longer than the stream itself. ClipRush AI turns a long livestream recording into a ranked set of ready-to-post vertical Shorts with synchronised captions.

The first use case is GTA 6 livestreams. The product starts as a personal creator tool and is designed to become a multi-user SaaS.

## Users

| User | Need |
|---|---|
| Solo gaming streamer (primary) | Post several Shorts per stream without hours of scrubbing and editing |
| Small creator team / editor | Shared workspace, review queue, consistent caption styles |
| Agency (later) | Many channels, batch export, billing per workspace |

## Principles

1. **Compliant by design.** Use official YouTube APIs and supported auth flows only. Never download, rip or scrape YouTube content or undocumented endpoints. Audiovisual analysis requires a file the creator uploads and attests rights to.
2. **Honest signals.** A signal that is unavailable is shown as unavailable, never guessed or silently scored as zero.
3. **Explainable ranking.** Every score stores its per-signal inputs and the weights used.
4. **Cheap to run.** Target infrastructure budget is ₹1,000–₹3,000 per month at launch. Prefer free and open-source tools; any paid service must be justified with its cost.

## Core flow

1. Create a project from a YouTube video URL.
2. Fetch permitted metadata (YouTube Data API v3).
3. Optionally connect the creator's YouTube channel (Google OAuth) to unlock audience-retention analytics for their own videos.
4. Upload the authorised source file and attest rights.
5. Background processing: probe, extract audio and frames, fetch retention, analyse, score.
6. Review ranked highlight candidates (approve/reject, see evidence and signal breakdown).
7. Create clips (15/30/45/60 s), trim, and style captions.
8. Render 1080 × 1920 H.264 MP4 at 30 or 60 fps.
9. Download individually or as a ZIP.

## Modules

| Module | Scope |
|---|---|
| A. YouTube integration | URL validation, ID extraction, Data API v3 metadata, embed preview, Google OAuth, Analytics API |
| B. Replay Intelligence | Own channel: `audienceWatchRatio` and `relativeRetentionPerformance` by `elapsedVideoTimeRatio`, converted to timestamps, with spike detection. Other creators: public metadata only; replay signal marked unavailable. |
| C. AI highlight detection | Frame sampling, audio analysis, transcription, gameplay classification (police chase, car crash, explosion, combat, funny NPC, unexpected event, exciting reaction), candidates with evidence and confidence |
| D. Highlight scoring | Configurable weights (replay 30%, visual 25%, audio 20%, retention 15%, dialogue 10%), re-normalised over available signals; signal and final scores stored separately |
| E. Video processing | FFmpeg extract/trim/9:16/H.264/audio sync/thumbnails |
| F. Captions & editor | Word-level transcription, caption editing, 3 presets, style customisation, preview, timeline trim |
| G. Export | MP4 1080 × 1920, 30/60 fps, single download, batch ZIP |

## Milestones

| # | Milestone | Status |
|---|---|---|
| 0 | **Project Foundation**: monorepo, schema + RLS, job queue, worker skeleton, UI shell, docs | ✅ Done |
| 1 | **Replay Intelligence prototype**: Data API metadata job; Google OAuth + encrypted token storage; `retention_fetch` job storing `retention_points` and `video_signals`; retention chart with detected spikes; web → worker dispatch with outbox reconciliation | ✅ Built; tested against mocked Google APIs, **not yet run against live Google/Supabase** |
| 1b | **Public Video Discovery**: moments in any public video from comment timestamps and chapters (official API, no video file) | ✅ Built; tested with mocked YouTube responses |
| 2 | Authorised uploads: browser upload with progress, rights attestation, ffprobe validation | ✅ Built: resumable (TUS) uploads with pause/resume, auto-continue after a dropped connection and resume after reload, tested with a 275 MB file. **S3/R2 adapter still to do** for hosted plans with small file limits |
| 3 | Media extraction and AI analysis: audio energy, transcription, pluggable vision provider, candidate generation | Partly built: **highlights from sound and motion** in the uploaded file (`highlight_detect`, ADR 0013), scored with the shared engine. **Vision/gameplay classification and dialogue signals still to do** |
| 4 | Scoring job and highlight review actions | |
| 5 | Clip rendering (FFmpeg 9:16, H.264, thumbnails) | ✅ Built and tested with real FFmpeg; fill, balanced and fit framing; quality measured (see ARCHITECTURE) |
| 6 | Captions: word timing, ASS burn-in, editor persistence, custom templates | ✅ Whisper word timing, ASS burn-in, saved editing, 3 presets, saved workspace templates |
| 7 | Export (single + ZIP, signed URLs, expiry) | ✅ Single download; ZIP of up to 50 shorts with SRT captions, signed URLs, 7-day expiry (expired ZIPs deleted on the next export) |
| 8 | SaaS: teams, billing, quotas, onboarding | |

## Non-goals (for now)

- Publishing directly to YouTube/TikTok/Instagram.
- Real-time clipping during a live stream.
- Analysing other creators' videos audiovisually without a licensed source file.
- Inferring "Most Replayed" timestamps for videos the user does not own; no official API provides them.

## Open questions

1. Which vision provider and budget per stream hour? This decides frame sampling density.
2. Where will the worker be hosted (VPS vs container platform)? This drives the cost and the maximum source size.
3. What is the maximum supported source length and size (e.g. 6 h / 20 GB)?
4. Which billing provider (Razorpay for INR, Stripe for international)?
5. Do 60 fps renders need to be on the free tier, or only on paid plans?
6. When does the Google OAuth verification process start? It is needed before more than 100 external users can connect channels.
