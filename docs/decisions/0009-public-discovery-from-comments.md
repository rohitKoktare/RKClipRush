# ADR 0009: Public Video Discovery from comment timestamps

**Status:** Accepted (2026-11-29)

**Context.** Retention and replay data exist only for the owner's own videos, and video files from other creators cannot be obtained from YouTube. Users still want to find the best moments in other creators' public videos.

**Decision.** Add a separate discovery path built only on official public data: video description (chapters) and public comments through the YouTube Data API. Timestamps in comments are extracted and clustered; each cluster is scored from distinct commenters, mentions (capped per commenter), engagement, chapter context and excited wording, with missing signals re-normalised. Results reuse `highlight_candidates` with `detector = comment_timestamps` and a `discovery` JSON column. They are presented as unverified audience interest, with guessed categories, no confidence value, and only short comment snippets stored.

**Consequences.** Works for any public video with timestamped comments, costs about 10 quota units per run, and needs no AI key. It cannot prove a moment is visually good and cannot produce clips; that needs an authorised video file. Videos with comments disabled, or with few timestamped comments, produce no candidates and the UI says so.
