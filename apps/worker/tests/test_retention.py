from __future__ import annotations

import math

import pytest

from app.replay.retention import (
    RetentionPoint,
    RetentionReportError,
    detect_retention_spikes,
    parse_retention_report,
    to_timestamps,
)


def make_report(values: list[float]) -> dict:
    """Shape of a YouTube Analytics API v2 reports.query response."""
    return {
        "kind": "youtubeAnalytics#resultTable",
        "columnHeaders": [
            {"name": "elapsedVideoTimeRatio", "columnType": "DIMENSION", "dataType": "FLOAT"},
            {"name": "audienceWatchRatio", "columnType": "METRIC", "dataType": "FLOAT"},
            {"name": "relativeRetentionPerformance", "columnType": "METRIC", "dataType": "FLOAT"},
        ],
        "rows": [[round((i + 1) / len(values), 2), v, 0.5] for i, v in enumerate(values)],
    }


def decaying_curve(n: int = 100) -> list[float]:
    """Typical retention: high at the start, decaying, with mild noise."""
    return [round(0.3 + 0.7 * math.exp(-i / 25) + 0.01 * math.sin(i * 1.7), 4) for i in range(n)]


def test_parse_report_sorts_and_reads_columns() -> None:
    report = make_report([0.9, 0.8])
    report["rows"].reverse()
    points = parse_retention_report(report)
    assert [p.elapsed_ratio for p in points] == [0.5, 1.0]
    assert points[0].audience_watch_ratio == 0.9
    assert points[0].relative_retention_performance == 0.5


def test_parse_report_without_relative_column() -> None:
    report = {
        "columnHeaders": [{"name": "elapsedVideoTimeRatio"}, {"name": "audienceWatchRatio"}],
        "rows": [[0.5, 1.2]],
    }
    assert parse_retention_report(report) == [RetentionPoint(0.5, 1.2, None)]


def test_parse_report_handles_no_rows() -> None:
    report = make_report([])
    assert parse_retention_report(report) == []


@pytest.mark.parametrize(
    "report",
    [
        {},
        {"columnHeaders": [{"name": "audienceWatchRatio"}], "rows": []},
        {
            "columnHeaders": [{"name": "elapsedVideoTimeRatio"}, {"name": "audienceWatchRatio"}],
            "rows": [[1.5, 1]],
        },
        {
            "columnHeaders": [{"name": "elapsedVideoTimeRatio"}, {"name": "audienceWatchRatio"}],
            "rows": [["x", 1]],
        },
    ],
)
def test_parse_report_rejects_invalid(report: dict) -> None:
    with pytest.raises(RetentionReportError):
        parse_retention_report(report)


def test_to_timestamps_converts_ratios_to_ranges() -> None:
    points = [RetentionPoint(0.25, 1.0), RetentionPoint(0.5, 0.8), RetentionPoint(1.0, 0.5)]
    timed = to_timestamps(points, duration_seconds=400)
    assert [(t.start_seconds, t.end_seconds) for t in timed] == [(0, 100), (100, 200), (200, 400)]


def test_to_timestamps_rejects_bad_duration() -> None:
    with pytest.raises(ValueError):
        to_timestamps([RetentionPoint(0.5, 1)], 0)


def test_detects_a_rewatched_segment() -> None:
    values = decaying_curve()
    # Viewers rewatch around 60-62% of the video (e.g. a crash replayed).
    for i in (60, 61, 62):
        values[i] += 0.35
    points = to_timestamps(parse_retention_report(make_report(values)), duration_seconds=10_000)
    spikes = detect_retention_spikes(points)

    assert len(spikes) == 1
    spike = spikes[0]
    assert spike.start_seconds == pytest.approx(6000)
    assert spike.end_seconds == pytest.approx(6300)
    assert 6000 <= spike.peak_seconds <= 6300
    assert 0.5 <= spike.intensity <= 1.0


def test_no_spikes_in_a_smooth_curve() -> None:
    points = to_timestamps(parse_retention_report(make_report(decaying_curve())), 10_000)
    assert detect_retention_spikes(points) == []


def test_too_little_data_returns_nothing() -> None:
    points = to_timestamps(parse_retention_report(make_report([1.0, 5.0, 1.0])), 300)
    assert detect_retention_spikes(points) == []
