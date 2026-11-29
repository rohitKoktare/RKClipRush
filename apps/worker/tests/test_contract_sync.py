"""Fails when enum values drift between TypeScript, Python and Postgres."""

from __future__ import annotations

import re
from enum import StrEnum

import pytest

from app.domain import enums

from .conftest import REPO_ROOT

TS_SOURCE = (REPO_ROOT / "packages/shared-types/src/enums.ts").read_text(encoding="utf-8")
SQL_SOURCE = "\n".join(
    p.read_text(encoding="utf-8") for p in sorted((REPO_ROOT / "supabase/migrations").glob("*.sql"))
)

# TS constant -> (Python enum, Postgres type)
MAPPING: dict[str, tuple[type[StrEnum], str]] = {
    "ORG_ROLES": (enums.OrgRole, "org_role"),
    "PROJECT_STATUSES": (enums.ProjectStatus, "project_status"),
    "JOB_TYPES": (enums.JobType, "job_type"),
    "JOB_STATUSES": (enums.JobStatus, "job_status"),
    "SIGNAL_TYPES": (enums.SignalType, "signal_type"),
    "SIGNAL_AVAILABILITY": (enums.SignalAvailability, "signal_availability"),
    "HIGHLIGHT_CATEGORIES": (enums.HighlightCategory, "highlight_category"),
    "REVIEW_STATUSES": (enums.ReviewStatus, "review_status"),
    "CLIP_STATUSES": (enums.ClipStatus, "clip_status"),
    "SOURCE_VIDEO_STATUSES": (enums.SourceVideoStatus, "source_video_status"),
    "RIGHTS_BASES": (enums.RightsBasis, "rights_basis"),
    "EXPORT_KINDS": (enums.ExportKind, "export_kind"),
    "EXPORT_STATUSES": (enums.ExportStatus, "export_status"),
}


def ts_values(name: str) -> list[str]:
    match = re.search(rf"export const {name} = \[(.*?)\] as const;", TS_SOURCE, re.S)
    assert match, f"{name} not found in enums.ts"
    return re.findall(r'"([^"]+)"', match.group(1))


def sql_values(type_name: str) -> list[str]:
    match = re.search(rf"create type public\.{type_name} as enum \((.*?)\);", SQL_SOURCE, re.S)
    assert match, f"enum type {type_name} not found in migrations"
    values = re.findall(r"'([^']+)'", match.group(1))
    # Later migrations may append values: alter type public.x add value [if not exists] 'v';
    added = re.findall(rf"alter type public\.{type_name} add value(?: if not exists)? '([^']+)'", SQL_SOURCE)
    return values + added


@pytest.mark.parametrize("ts_name", MAPPING)
def test_enum_values_match(ts_name: str) -> None:
    py_enum, sql_type = MAPPING[ts_name]
    expected = ts_values(ts_name)
    assert [m.value for m in py_enum] == expected, f"Python {py_enum.__name__} != TS {ts_name}"
    assert sql_values(sql_type) == expected, f"Postgres {sql_type} != TS {ts_name}"


def test_every_ts_enum_is_checked() -> None:
    declared = set(re.findall(r"export const (\w+) = \[", TS_SOURCE)) - {"CLIP_DURATIONS"}
    assert declared == set(MAPPING)


def test_clip_durations_match() -> None:
    match = re.search(r"export const CLIP_DURATIONS = \[(.*?)\] as const;", TS_SOURCE)
    assert match
    assert tuple(int(v) for v in re.findall(r"\d+", match.group(1))) == enums.CLIP_DURATIONS
    assert "target_duration in (15, 30, 45, 60)" in SQL_SOURCE
