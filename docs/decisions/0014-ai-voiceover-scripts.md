# ADR 0014: AI voiceover scripts are drafts from a pluggable provider, off by default

**Status:** Accepted (2026-11-30)

**Context.** Silent gameplay clips have nothing to caption, so the voiceover has nothing to read. A language model can draft a short hook-first script. The project rules require explaining any paid service and preferring free options, and the creator must stay in control of what is published.

**Decision.**

- A `script_generate` job (payload `clipId`, `tone`, optional `hint`) asks the configured provider for a script and returns the lines, timed to the short, **in the job result only**. Nothing is written to captions. The editor shows the draft; **Use this script** replaces the captions with the lines, marks them Spoken and turns the voiceover on; the creator edits like any caption.
- Providers behind a `ScriptWriter` interface, chosen by `SCRIPT_PROVIDER`:
  - `anthropic`: Claude through the official `anthropic` Python SDK (optional `[ai]` extra), structured JSON output (`output_config.format`), effort `low` by default (`SCRIPT_EFFORT`), and the server-side refusal fallback (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`) on models that support it. Model `SCRIPT_MODEL`, default `claude-opus-5-5`. Paid per script.
  - `ollama`: a local open-source model over Ollama's HTTP API (`OLLAMA_URL`, `OLLAMA_MODEL`), JSON-schema output. Free, slower, lower quality.
  - `none` (default): the button is disabled and says how to turn it on. The worker's `GET /capabilities` tells the web app which provider is configured and whether it is paid.
- Only text is sent: video and clip titles, tone, the creator's hint and speech already transcribed from the clip. Never video or audio. The panel says so and names the provider.
- The prompt states a word budget from the clip length (2.4 words/s, 90%) and forbids inventing specifics the context doesn't support. The worker drops whole lines over budget and times the rest in proportion to their words.
- Cost guard: `SCRIPT_DAILY_LIMIT` scripts per workspace per day (default 50) for the paid provider.

**Consequences.**

- Cost with the default model (`claude-opus-5-5`, $4 / $20 per million input/output tokens): a request is about 700 input tokens and a few hundred output tokens including thinking at low effort, so roughly $0.005 to $0.02 (about ₹0.4 to ₹1.7) per script. This is an estimate, not a measurement; check usage in the Anthropic Console. `SCRIPT_MODEL=claude-haiku-5-5` ($0.10 / $0.50) is far cheaper if its scripts are good enough, and that is the creator's call.
- The AI cannot see the video, so a hint matters; the panel asks for one.
- Verified end to end in a real browser against a stand-in for Ollama's API (draft, review, insert, render, Whisper hears the lines). The Claude provider is tested against the real SDK with a mocked HTTP layer (request shape, fallback beta, schema, error mapping) but has **not** been run against the live API, because no key was available.
