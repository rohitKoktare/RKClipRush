from __future__ import annotations

import json

import pytest

from app.domain.enums import SignalType
from app.scoring.engine import DEFAULT_WEIGHTS, compute_highlight_score

from .conftest import REPO_ROOT

FIXTURE = json.loads(
    (REPO_ROOT / "packages/shared-types/fixtures/scoring-vectors.json").read_text(encoding="utf-8")
)


def test_default_weights_match_shared_fixture() -> None:
    assert {k.value: v for k, v in DEFAULT_WEIGHTS.items()} == FIXTURE["weights"]


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: c["name"])
def test_shared_vectors(case: dict) -> None:
    inputs = {SignalType(k): v for k, v in case["inputs"].items()}
    weights = {SignalType(k): v for k, v in FIXTURE["weights"].items()}
    result = compute_highlight_score(inputs, weights)
    expected = case["expected"]
    if expected["finalScore"] is None:
        assert result.final_score is None
    else:
        assert result.final_score == pytest.approx(expected["finalScore"], abs=1e-9)
    assert result.coverage == pytest.approx(expected["coverage"], abs=1e-9)


def test_effective_weights_sum_to_one_over_available_signals() -> None:
    result = compute_highlight_score({SignalType.AUDIO_EXCITEMENT: 0.5, SignalType.DIALOGUE_CONTEXT: 0.1})
    assert sum(c.effective_weight for c in result.signals) == pytest.approx(1.0)
    replay = next(c for c in result.signals if c.signal is SignalType.REPLAY_INTENSITY)
    assert replay.score is None
    assert replay.effective_weight == 0


@pytest.mark.parametrize("bad", [-0.1, 1.01, float("nan")])
def test_rejects_out_of_range_scores(bad: float) -> None:
    with pytest.raises(ValueError):
        compute_highlight_score({SignalType.AUDIO_EXCITEMENT: bad})


def test_rejects_negative_weights() -> None:
    with pytest.raises(ValueError):
        compute_highlight_score(
            {SignalType.AUDIO_EXCITEMENT: 0.5}, {**DEFAULT_WEIGHTS, SignalType.AUDIO_EXCITEMENT: -1}
        )
