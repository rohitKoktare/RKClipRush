# ADR 0011: Background music and voiceover rendered by the worker with Piper

**Status:** Accepted (2026-11-30)

**Context.** Creators want a short to have more than the game sound: background music they choose (and the part of the song they choose), and a voice reading the captions, often instead of the game audio. The project budget rules out paid text-to-speech, and the product must not ship content it has no right to use.

**Decision.**

- **One mix, in the existing render.** `clip_render` mixes up to three inputs in the same FFmpeg command that cuts and frames the video: the source audio, a slice of an uploaded music track, and a voiceover track. Settings live in `clips.audio` (jsonb, like `caption_style` and `crop`) and are validated by Zod in the app and pydantic in the worker. A limiter (auto-gain off) catches peaks; ducking is a `volume` expression with 0.15 s ramps, built from the times the voice actually speaks.
- **Music is a workspace library.** `audio_tracks` belongs to an organization, not a project, so a song can be reused. Uploads go to a private `audio-tracks` bucket, the uploader attests their right to use the track (same `rights_basis` as source videos), and the editor warns that popular songs usually need a licence. We bundle no music.
- **Voiceover uses Piper** (open source, CPU, no API key). Each caption is spoken at its start time; a line that would run into the next caption is re-spoken up to 35% faster, then cut with a short fade. The render result reports how many lines were sped up or cut.
- **The user chooses which lines are spoken.** Each caption has a voiceover flag. Transcribed captions default to off, because the video already contains that speech; typed captions default to on. Lines are fitted against the next *spoken* line, not the next caption.
- **Only commercially usable voices.** Most Piper voices are trained on non-commercial data (CC BY-NC-SA), including the Hindi ones. We offer only voices whose model cards state CC0, public domain or CC BY 4.0: Joe, John, Kristin (US) and Cori (UK). The list is shared by the web contract and the worker and checked by a test.
- **No voice preview in the browser.** The editor previews music in sync with the video, but the voice is only heard in the render. A browser voice would sound different and mislead.

**Consequences.**

- Free to run. The worker downloads each voice once (about 60 MB) from the official `rhasspy/piper-voices` repository into `VOICES_DIR`. Speaking a line takes well under a second on CPU after the first load.
- English only until a commercially licensed voice exists for other languages, or a paid TTS is added behind the `Speaker` interface with its cost explained.
- Cori is CC BY 4.0, so a public launch should credit the NVIDIA Hi-Fi TTS dataset (for example on a credits page).
- Music copyright stays the user's responsibility, backed by the attestation; YouTube may still claim or mute a Short.
