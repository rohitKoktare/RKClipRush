"""Highlight scoring engine (Module D).

Source of truth for scoring. packages/shared-types/src/scoring.ts is a port
for UI display; both are tested against
packages/shared-types/fixtures/scoring-vectors.json.

Rules
  * Each signal score is in [0, 1], or None when the signal is unavailable.
  * Unavailable signals are excluded and the remaining weights re-normalised,
    so a video without replay data is not penalised for it.
  * `coverage` = share of the configured weight backed by data, so the UI can
    flag scores built on thin evidence.
  * No available signals => final score None (never 0).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from app.domain.enums import SignalType

SCORING_VERSION = "weighted-renormalised-v1"

# Initial hypotheses, not tuned values. Snapshotted onto every scored candidate.
DEFAULT_WEIGHTS: Mapping[SignalType, float] = {
    SignalType.REPLAY_INTENSITY: 0.30,
    SignalType.VISUAL_EXCITEMENT: 0.25,
    SignalType.AUDIO_EXCITEMENT: 0.20,
    SignalType.AUDIENCE_RETENTION: 0.15,
    SignalType.DIALOGUE_CONTEXT: 0.10,
}


@dataclass(frozen=True, slots=True)
class SignalContribution:
    signal: SignalType
    score: float | None
    weight: float
    effective_weight: float


@dataclass(frozen=True, slots=True)
class ScoreResult:
    final_score: float | None
    coverage: float
    signals: tuple[SignalContribution, ...]
    version: str = SCORING_VERSION


def compute_highlight_score(
    inputs: Mapping[SignalType, float | None],
    weights: Mapping[SignalType, float] = DEFAULT_WEIGHTS,
) -> ScoreResult:
    total_weight = 0.0
    available_weight = 0.0

    for signal in SignalType:
        weight = weights.get(signal, 0.0)
        if not math.isfinite(weight) or weight < 0:
            raise ValueError(f"weight for {signal} must be a finite number >= 0")
        total_weight += weight
        score = inputs.get(signal)
        if score is None:
            continue
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise ValueError(f"score for {signal} must be within [0, 1]")
        available_weight += weight

    contributions = tuple(
        SignalContribution(
            signal=signal,
            score=inputs.get(signal),
            weight=weights.get(signal, 0.0),
            effective_weight=(
                weights.get(signal, 0.0) / available_weight
                if inputs.get(signal) is not None and available_weight > 0
                else 0.0
            ),
        )
        for signal in SignalType
    )

    final = (
        sum((c.score or 0.0) * c.effective_weight for c in contributions) if available_weight > 0 else None
    )
    coverage = available_weight / total_weight if total_weight > 0 else 0.0
    return ScoreResult(final_score=final, coverage=coverage, signals=contributions)
