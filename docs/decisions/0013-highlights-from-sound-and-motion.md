# ADR 0013: Find highlights in the video file from sound first, then motion around it

**Status:** Accepted (2026-11-30)

**Context.** The product promises to find the best moments in a long stream. Until now only YouTube-side signals existed (public comment timestamps for any video, retention for your own channel). Nothing looked at the uploaded file itself. Decoding video is the expensive part: on this machine a full low-resolution pass over an 18.8-minute 1080p VP9 video took 201 s, so a 3-hour stream would take about 30 minutes. The audio pass for the same video took 4 s.

**Decision.** A `highlight_detect` job (payload `sourceVideoId`) works in two stages:

1. **Sound, whole video.** Loudness every 0.5 s (streamed, so long videos never sit in memory), compared with a rolling median of the surrounding minute, plus credit for sudden rises. The 16 strongest peaks at least 40 s apart become candidates; near-silence never counts.
2. **Motion, only around candidates.** Frames at 2 fps, 64×36 grayscale, for 12 s around each peak and for 12 evenly spaced 6 s reference samples. Motion is the 75th percentile of frame-to-frame change, so a single hard cut (a compilation's next clip, a menu) barely counts and sustained action does. The cost stays about the same however long the video is.

Each signal score is a percentile within this video. They go through the shared scoring engine: `audio_excitement` and `visual_excitement` are measured; replay, retention and dialogue are stored as **unavailable** with null scores, never zero, so coverage shows 45%. The 10 best are saved as `highlight_candidates` (detector `media_signals`) with one `highlight_scores` row per signal; re-running replaces them, and shorts already made from old candidates are kept.

**Consequences.**

- Measured: 44–47 s for a 16.6-minute 720p H.264 video and about 73 s for the 18.8-minute VP9 one (most of it decoding around candidates).
- Titles say what was measured ("Loud, fast action at 12:40"), not what happened. The category stays `other` and no confidence is claimed. On the GTA compilation the top results were a tiger attack, a world-flipping glitch and the moment the user had picked by hand, but a menu or a streamer shouting can also rank high, so people review before posting.
- A video with no audio is refused with an explanation (moments are found from sound first).
- Scores are relative to the video: the best moment of a calm video still scores high. Absolute "how exciting" needs learned models, which can be added as more signals later (for example dialogue from Whisper transcripts or a vision model with its cost explained).
