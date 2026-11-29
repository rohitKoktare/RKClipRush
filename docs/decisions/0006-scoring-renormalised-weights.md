# ADR 0006: Scoring with re-normalised weights; Python is the source of truth

**Status:** Accepted (2026-11-28)

**Context.** Not every signal exists for every video. Treating a missing signal as zero would rank other creators' videos and metadata-only projects unfairly.

**Decision.** `final = Σ score·w / Σ w` over available signals; `coverage` reports how much of the weighting is backed by data; no data gives a null score. Weights (30/25/20/15/10) are configurable hypotheses and are snapshotted with every score. Python (`app/scoring/engine.py`) is authoritative; the TypeScript port exists for display. Both are tested against `packages/shared-types/fixtures/scoring-vectors.json`.

**Consequences.** Scores are comparable and explainable. A score built from one signal can look as high as one built from five, so the UI shows coverage alongside the score.
