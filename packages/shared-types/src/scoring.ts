import { SIGNAL_TYPES, type SignalType } from "./enums";

/**
 * Initial scoring weights (Module D). These are hypotheses, not facts:
 * they are configurable and are snapshotted onto every scored candidate so
 * results stay explainable after the weights change.
 *
 * The Python worker is the source of truth for scoring
 * (apps/worker/app/scoring/engine.py). This TypeScript port exists so the UI
 * can display and preview scores. Both implementations are tested against
 * the same vectors in ../fixtures/scoring-vectors.json.
 */
export const DEFAULT_SIGNAL_WEIGHTS: Readonly<Record<SignalType, number>> = {
  replay_intensity: 0.3,
  visual_excitement: 0.25,
  audio_excitement: 0.2,
  audience_retention: 0.15,
  dialogue_context: 0.1,
};

export const SIGNAL_LABELS: Readonly<Record<SignalType, string>> = {
  replay_intensity: "Replay intensity",
  visual_excitement: "Visual excitement",
  audio_excitement: "Audio excitement",
  audience_retention: "Audience retention",
  dialogue_context: "Dialogue / context",
};

/** One signal's contribution to a highlight's score. `score` is null when the signal is unavailable. */
export interface SignalScore {
  signal: SignalType;
  score: number | null;
  weight: number;
  /** Weight actually applied after re-normalising across available signals (0 if unavailable). */
  effectiveWeight: number;
}

export interface HighlightScoreResult {
  /** Weighted score in [0, 1], or null when no weighted signal is available. */
  finalScore: number | null;
  /** Share of configured weight backed by available signals, in [0, 1]. */
  coverage: number;
  signals: SignalScore[];
}

export type SignalInputs = Partial<Record<SignalType, number | null>>;

/**
 * Combines per-signal scores into a final score.
 *
 * Missing signals are excluded and the remaining weights are re-normalised,
 * so a video without replay data is not penalised for it. `coverage` reports
 * how much of the intended weighting was actually backed by data.
 */
export function computeHighlightScore(
  inputs: SignalInputs,
  weights: Readonly<Record<SignalType, number>> = DEFAULT_SIGNAL_WEIGHTS,
): HighlightScoreResult {
  let totalWeight = 0;
  let availableWeight = 0;

  for (const signal of SIGNAL_TYPES) {
    const weight = weights[signal];
    if (!Number.isFinite(weight) || weight < 0) {
      throw new RangeError(`Weight for ${signal} must be a finite number >= 0`);
    }
    totalWeight += weight;
    const score = inputs[signal];
    if (score === null || score === undefined) continue;
    if (!Number.isFinite(score) || score < 0 || score > 1) {
      throw new RangeError(`Score for ${signal} must be within [0, 1]`);
    }
    availableWeight += weight;
  }

  const signals: SignalScore[] = SIGNAL_TYPES.map((signal) => {
    const score = inputs[signal] ?? null;
    const weight = weights[signal];
    const effectiveWeight = score !== null && availableWeight > 0 ? weight / availableWeight : 0;
    return { signal, score, weight, effectiveWeight };
  });

  const finalScore =
    availableWeight > 0
      ? signals.reduce((sum, s) => sum + (s.score ?? 0) * s.effectiveWeight, 0)
      : null;

  return {
    finalScore,
    coverage: totalWeight > 0 ? availableWeight / totalWeight : 0,
    signals,
  };
}
