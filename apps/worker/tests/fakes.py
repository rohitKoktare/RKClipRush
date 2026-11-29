"""Test doubles: an in-memory Repository and a scriptable Google HTTP transport."""

from __future__ import annotations

import base64
import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs

import httpx

from app.config import Settings
from app.jobs.deps import Deps
from app.security.token_cipher import TokenCipher
from app.youtube.google_api import (
    SCOPE_ANALYTICS_READONLY,
    SCOPE_YOUTUBE_READONLY,
    GoogleOAuthClient,
    YouTubeAnalyticsClient,
    YouTubeDataClient,
)

ORG = "00000000-0000-4000-8000-0000000000aa"
OTHER_ORG = "00000000-0000-4000-8000-0000000000bb"
USER = "00000000-0000-4000-8000-0000000000cc"
PROJECT = "00000000-0000-4000-8000-0000000000dd"
VIDEO = "dQw4w9WgXcQ"
CHANNEL = "UC_own_channel_000000000"
KEY_B64 = base64.b64encode(b"k" * 32).decode()


@dataclass
class FakeRepo:
    projects: dict[str, dict[str, Any]] = field(default_factory=dict)
    connections: dict[str, dict[str, Any]] = field(default_factory=dict)
    secrets: dict[str, bytes] = field(default_factory=dict)
    retention: dict[tuple[str, float], dict[str, Any]] = field(default_factory=dict)
    signals: dict[tuple[str, str, str], dict[str, Any]] = field(default_factory=dict)
    queued_jobs: list[dict[str, Any]] = field(default_factory=list)
    discovery: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)
    clips: dict[str, dict[str, Any]] = field(default_factory=dict)
    templates: dict[str, dict[str, Any]] = field(default_factory=dict)
    captions: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    audio_tracks: dict[str, dict[str, Any]] = field(default_factory=dict)

    def get_audio_track(self, track_id: str) -> dict[str, Any] | None:
        return self.audio_tracks.get(track_id)

    jobs_today: int = 0
    exports: dict[str, dict[str, Any]] = field(default_factory=dict)
    export_items: dict[str, list[str]] = field(default_factory=dict)

    def get_export(self, export_id: str) -> dict[str, Any] | None:
        e = self.exports.get(export_id)
        return {"id": export_id, **e} if e else None

    def update_export(self, export_id: str, fields: dict[str, Any]) -> None:
        self.exports[export_id].update(fields)

    def list_export_clips(self, export_id: str) -> list[dict[str, Any]]:
        return [
            {"id": cid, **self.clips[cid]}
            for cid in self.export_items.get(export_id, [])
            if cid in self.clips
        ]

    def list_expired_exports(self, organization_id: str, now_iso: str) -> list[dict[str, Any]]:
        return [
            {"id": eid, "storage_path": e.get("storage_path")}
            for eid, e in self.exports.items()
            if e["organization_id"] == organization_id
            and e.get("status") == "ready"
            and e.get("expires_at")
            and e["expires_at"] < now_iso
        ]

    def count_jobs_since(self, organization_id: str, job_type: str, since_iso: str) -> int:
        return self.jobs_today

    media_candidates: list[tuple[dict[str, Any], list[dict[str, Any]]]] = field(default_factory=list)

    def replace_media_candidates(
        self, project_id: str, items: list[tuple[dict[str, Any], list[dict[str, Any]]]]
    ) -> None:
        self.media_candidates = [(row, scores) for row, scores in items if row["project_id"] == project_id]

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        return self.projects.get(project_id)

    def update_project(self, project_id: str, fields: dict[str, Any]) -> None:
        self.projects[project_id].update(fields)

    def find_connection_id(self, organization_id: str, channel_id: str) -> str | None:
        for cid, c in self.connections.items():
            if (
                c["organization_id"] == organization_id
                and c["channel_id"] == channel_id
                and c["status"] == "active"
            ):
                return cid
        return None

    def get_connection(self, connection_id: str) -> dict[str, Any] | None:
        c = self.connections.get(connection_id)
        return {"id": connection_id, **c} if c else None

    def update_connection(self, connection_id: str, fields: dict[str, Any]) -> None:
        self.connections[connection_id].update(fields)

    def upsert_connection(self, row: dict[str, Any]) -> str:
        for cid, c in self.connections.items():
            if c["organization_id"] == row["organization_id"] and c["channel_id"] == row["channel_id"]:
                c.update(row)
                return cid
        cid = f"00000000-0000-4000-8000-{len(self.connections) + 1:012d}"
        self.connections[cid] = dict(row)
        return cid

    def get_refresh_token_ciphertext(self, connection_id: str) -> bytes | None:
        return self.secrets.get(connection_id)

    def upsert_connection_secret(self, connection_id: str, refresh_token_ciphertext: bytes) -> None:
        self.secrets[connection_id] = refresh_token_ciphertext

    def delete_connection_secret(self, connection_id: str) -> None:
        self.secrets.pop(connection_id, None)

    def link_projects_to_connection(self, organization_id: str, channel_id: str, connection_id: str) -> int:
        n = 0
        for p in self.projects.values():
            if (
                p["organization_id"] == organization_id
                and (p.get("youtube_metadata") or {}).get("channelId") == channel_id
            ):
                p["youtube_connection_id"] = connection_id
                n += 1
        return n

    def unlink_projects_from_connection(self, connection_id: str) -> None:
        for p in self.projects.values():
            if p.get("youtube_connection_id") == connection_id:
                p["youtube_connection_id"] = None

    def upsert_retention_points(self, rows: list[dict[str, Any]]) -> None:
        for r in rows:
            self.retention[(r["project_id"], r["elapsed_ratio"])] = r

    def upsert_video_signals(self, rows: list[dict[str, Any]]) -> None:
        for r in rows:
            self.signals[(r["project_id"], r["signal_type"], r["provider"])] = r

    def list_stale_queued_jobs(self, older_than_seconds: int, limit: int = 50) -> list[dict[str, Any]]:
        return self.queued_jobs[:limit]

    def replace_discovery_candidates(self, project_id: str, rows: list[dict[str, Any]]) -> None:
        self.discovery[project_id] = list(rows)

    def get_source_video(self, source_video_id: str) -> dict[str, Any] | None:
        return self.sources.get(source_video_id)

    def update_source_video(self, source_video_id: str, fields: dict[str, Any]) -> None:
        self.sources[source_video_id].update(fields)

    def get_clip(self, clip_id: str) -> dict[str, Any] | None:
        return self.clips.get(clip_id)

    def update_clip(self, clip_id: str, fields: dict[str, Any]) -> None:
        self.clips[clip_id].update(fields)

    def get_caption_template_style(self, template_id: str) -> dict[str, Any] | None:
        return self.templates.get(template_id)

    def list_captions(self, clip_id: str) -> list[dict[str, Any]]:
        return sorted(self.captions.get(clip_id, []), key=lambda r: r["segment_index"])

    def replace_captions(self, clip_id: str, rows: list[dict[str, Any]]) -> None:
        self.captions[clip_id] = list(rows)

    def signal(self, signal_type: str) -> dict[str, Any]:
        return self.signals[(PROJECT, signal_type, "youtube_analytics")]


Route = Callable[[httpx.Request], httpx.Response]


@dataclass
class FakeGoogle:
    """Routes requests by host+path. Records every request for assertions."""

    routes: dict[str, Route] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = f"{request.url.host}{request.url.path}"
        if key not in self.routes:
            return httpx.Response(404, json={"error": {"message": f"no route {key}"}})
        return self.routes[key](request)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handle))

    def form(self, index: int) -> dict[str, str]:
        return {k: v[0] for k, v in parse_qs(self.requests[index].content.decode()).items()}

    def paths(self) -> list[str]:
        return [f"{r.url.host}{r.url.path}" for r in self.requests]


def json_response(body: Any, status: int = 200) -> Route:
    return lambda _r: httpx.Response(status, json=body)


def video_body(channel_id: str = CHANNEL, duration: str = "PT2H46M40S", live: str = "none") -> dict[str, Any]:
    return {
        "items": [
            {
                "id": VIDEO,
                "snippet": {
                    "title": "GTA 6 heist stream",
                    "channelId": channel_id,
                    "channelTitle": "My Channel",
                    "publishedAt": "2026-11-20T18:00:00Z",
                    "liveBroadcastContent": live,
                    "thumbnails": {
                        "default": {"url": "https://i.ytimg.com/d.jpg"},
                        "high": {"url": "https://i.ytimg.com/h.jpg"},
                    },
                },
                "contentDetails": {"duration": duration},
            }
        ]
    }


def retention_body(spike_at: tuple[int, ...] = (60, 61, 62)) -> dict[str, Any]:
    values = [0.3 + 0.7 * math.exp(-i / 25) + 0.01 * math.sin(i * 1.7) for i in range(100)]
    for i in spike_at:
        values[i] += 0.35
    return {
        "kind": "youtubeAnalytics#resultTable",
        "columnHeaders": [
            {"name": "elapsedVideoTimeRatio"},
            {"name": "audienceWatchRatio"},
            {"name": "relativeRetentionPerformance"},
        ],
        "rows": [[round((i + 1) / 100, 2), v, 0.6] for i, v in enumerate(values)],
    }


def token_body(
    scopes: tuple[str, ...] = (SCOPE_YOUTUBE_READONLY, SCOPE_ANALYTICS_READONLY),
    refresh: str | None = "refresh-1",
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "access_token": "access-1",
        "expires_in": 3599,
        "scope": " ".join(("openid", *scopes)),
    }
    if refresh:
        body["refresh_token"] = refresh
    return body


def make_deps(repo: FakeRepo, google: FakeGoogle, **settings_overrides: Any) -> Deps:
    client = google.client()
    return Deps(
        settings=Settings(**settings_overrides),
        repo=repo,
        youtube=YouTubeDataClient("yt-key", client=client),
        oauth=GoogleOAuthClient("client-id", "client-secret", client=client),
        analytics=YouTubeAnalyticsClient(client=client),
        cipher=TokenCipher(KEY_B64),
    )


def decode_json(request: httpx.Request) -> Any:
    return json.loads(request.content)
