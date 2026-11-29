"""Apply the Supabase migrations to a throwaway Postgres and check RLS behaviour.

No Docker or Supabase CLI needed: uses `pgserver` (pip-installable Postgres)
plus supabase_stubs.sql for the auth/storage pieces Supabase normally provides.

    python -m venv .venv-db && .venv-db/Scripts/pip install -r supabase/tests/requirements.txt
    .venv-db/Scripts/python supabase/tests/verify_migrations.py

This complements, and does not replace, `supabase db reset` against the real
Supabase stack before deploying.
"""

from __future__ import annotations

import sys
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

import pgserver
import psycopg
from psycopg import errors

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = sorted((ROOT / "migrations").glob("*.sql"))
STUBS = Path(__file__).with_name("supabase_stubs.sql")
SEED = ROOT / "seed.sql"

failures: list[str] = []


def check(name: str, fn: Callable[[], None]) -> None:
    try:
        fn()
    except AssertionError as exc:
        failures.append(f"{name}: {exc}")
        print(f"  FAIL  {name}: {exc}")
    else:
        print(f"  ok    {name}")


def as_user(conn: psycopg.Connection, user_id: str | None, role: str = "authenticated") -> None:
    conn.execute("reset role")
    conn.execute("select set_config('request.jwt.claim.sub', %s, false)", (user_id or "",))
    conn.execute(f"set role {role}")


def as_admin(conn: psycopg.Connection) -> None:
    conn.execute("reset role")
    conn.execute("select set_config('request.jwt.claim.sub', '', false)")


def expect_error(conn: psycopg.Connection, sql: str, params: tuple = (), *kinds: type[Exception]) -> None:
    kinds = kinds or (errors.InsufficientPrivilege,)
    try:
        with conn.transaction():
            conn.execute(sql, params)
    except kinds:
        return
    raise AssertionError(f"expected {[k.__name__ for k in kinds]} for: {sql.strip()[:90]}")


def main() -> int:
    # Windows keeps the Postgres log open briefly after shutdown.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        server = pgserver.get_server(tmp, cleanup_mode="stop")
        try:
            run_checks(server.get_uri())
        finally:
            server.cleanup()

    print()
    if failures:
        print(f"{len(failures)} check(s) failed")
        return 1
    print("All migration checks passed")
    return 0


def run_checks(uri: str) -> None:
    with psycopg.connect(uri, autocommit=True) as conn:
        print("Applying stubs and migrations")
        conn.execute(STUBS.read_text(encoding="utf-8"))
        for path in MIGRATIONS:
            print(f"  - {path.name}")
            conn.execute(path.read_text(encoding="utf-8"))
        conn.execute(SEED.read_text(encoding="utf-8"))

        # Two users, each bootstrapped by the on_auth_user_created trigger.
        user_a, user_b = str(uuid.uuid4()), str(uuid.uuid4())
        conn.execute(
            "insert into auth.users (id, email, raw_user_meta_data) values (%s, 'alice@example.com', '{\"full_name\":\"Alice\"}'), (%s, 'bob@example.com', '{}')",
            (user_a, user_b),
        )
        org_a = conn.execute("select default_organization_id from profiles where id = %s", (user_a,)).fetchone()[0]
        org_b = conn.execute("select default_organization_id from profiles where id = %s", (user_b,)).fetchone()[0]

        print("Checks")

        def bootstrap() -> None:
            row = conn.execute(
                "select o.name, o.is_personal, m.role, s.plan from organizations o "
                "join organization_members m on m.organization_id = o.id "
                "join subscriptions s on s.organization_id = o.id where o.id = %s",
                (org_a,),
            ).fetchone()
            assert row == ("alice's workspace", True, "owner", "free"), row

        check("sign-up creates profile, personal org, owner membership, free plan", bootstrap)

        def presets() -> None:
            as_user(conn, user_a)
            n = conn.execute("select count(*) from caption_templates where is_system").fetchone()[0]
            assert n == 3, n

        check("system caption presets are visible to users", presets)

        project_a: dict[str, str] = {}

        def create_project() -> None:
            as_user(conn, user_a)
            pid = conn.execute(
                "insert into projects (organization_id, created_by, title, youtube_video_id) "
                "values (%s, %s, 'Heist stream', 'dQw4w9WgXcQ') returning id",
                (org_a, user_a),
            ).fetchone()[0]
            project_a["id"] = str(pid)

        check("member can create a project in their org", create_project)

        def isolation() -> None:
            as_user(conn, user_b)
            n = conn.execute("select count(*) from projects").fetchone()[0]
            assert n == 0, f"user B sees {n} projects"
            as_user(conn, user_a)
            n = conn.execute("select count(*) from projects").fetchone()[0]
            assert n == 1, f"user A sees {n} projects"

        check("projects are isolated between organizations", isolation)

        def foreign_insert() -> None:
            as_user(conn, user_b)
            expect_error(
                conn,
                "insert into projects (organization_id, created_by, title) values (%s, %s, 'x')",
                (org_a, user_b),
            )

        check("user cannot create a project in another org", foreign_insert)

        def anon_blocked() -> None:
            as_user(conn, None, role="anon")
            expect_error(conn, "select * from projects")

        check("anon role has no table access", anon_blocked)

        def pipeline_status() -> None:
            as_user(conn, user_a)
            expect_error(
                conn,
                "update projects set status = 'ready_for_review' where id = %s",
                (project_a["id"],),
            )
            conn.execute("update projects set title = 'Renamed' where id = %s", (project_a["id"],))

        check("user can rename but not set pipeline status", pipeline_status)

        def invalid_video_id() -> None:
            as_user(conn, user_a)
            expect_error(
                conn,
                "insert into projects (organization_id, created_by, title, youtube_video_id) values (%s, %s, 'x', 'bad')",
                (org_a, user_a),
                errors.CheckViolation,
            )

        check("invalid YouTube video IDs are rejected", invalid_video_id)

        def jobs() -> None:
            as_user(conn, user_a)
            expect_error(
                conn,
                "insert into processing_jobs (organization_id, project_id, created_by, type, idempotency_key, status) "
                "values (%s, %s, %s, 'diagnostic', 'k1', 'succeeded')",
                (org_a, project_a["id"], user_a),
            )
            status = conn.execute(
                "insert into processing_jobs (organization_id, project_id, created_by, type, idempotency_key) "
                "values (%s, %s, %s, 'diagnostic', 'k1') returning status",
                (org_a, project_a["id"], user_a),
            ).fetchone()[0]
            assert status == "queued", status
            expect_error(
                conn,
                "insert into processing_jobs (organization_id, project_id, created_by, type, idempotency_key) "
                "values (%s, %s, %s, 'diagnostic', 'k1')",
                (org_a, project_a["id"], user_a),
                errors.UniqueViolation,
            )
            expect_error(conn, "update processing_jobs set status = 'succeeded'")

        check("jobs: users queue only, cannot set status, idempotency key is unique", jobs)

        def secrets() -> None:
            as_admin(conn)
            cid = conn.execute(
                "insert into youtube_connections (organization_id, google_subject, channel_id) "
                "values (%s, 'sub', 'UC123') returning id",
                (org_a,),
            ).fetchone()[0]
            conn.execute(
                "insert into youtube_connection_secrets (connection_id, encrypted_refresh_token) values (%s, '\\x00')",
                (cid,),
            )
            as_user(conn, user_a)
            n = conn.execute("select count(*) from youtube_connections").fetchone()[0]
            assert n == 1, n
            expect_error(conn, "select * from youtube_connection_secrets")
            as_user(conn, None, role="service_role")
            n = conn.execute("select count(*) from youtube_connection_secrets").fetchone()[0]
            assert n == 1, n

        check("OAuth secrets are readable by the service role only", secrets)

        def cross_org_fk() -> None:
            as_admin(conn)
            expect_error(
                conn,
                "insert into source_videos (organization_id, project_id, storage_path, rights_basis) "
                "values (%s, %s, 'x/y.mp4', 'own_content')",
                (org_b, project_a["id"]),
                errors.ForeignKeyViolation,
            )

        check("composite FKs block cross-organization references", cross_org_fk)

        def source_upload_path() -> None:
            as_user(conn, user_a)
            expect_error(
                conn,
                "insert into source_videos (organization_id, project_id, uploaded_by, storage_path, rights_basis, rights_attested_by) "
                "values (%s, %s, %s, %s, 'own_content', %s)",
                (org_a, project_a["id"], user_a, f"{org_b}/{project_a['id']}/v.mp4", user_a),
            )
            conn.execute(
                "insert into source_videos (organization_id, project_id, uploaded_by, storage_path, rights_basis, rights_attested_by) "
                "values (%s, %s, %s, %s, 'own_content', %s)",
                (org_a, project_a["id"], user_a, f"{org_a}/{project_a['id']}/v.mp4", user_a),
            )

        check("source video rows must use the org's storage folder and attest rights", source_upload_path)

        def storage() -> None:
            as_user(conn, user_a)
            conn.execute(
                "insert into storage.objects (bucket_id, name) values ('source-videos', %s)",
                (f"{org_a}/p/v.mp4",),
            )
            expect_error(
                conn,
                "insert into storage.objects (bucket_id, name) values ('source-videos', %s)",
                (f"{org_b}/p/v.mp4",),
            )
            expect_error(
                conn,
                "insert into storage.objects (bucket_id, name) values ('source-videos', 'not-a-uuid/v.mp4')",
            )
            expect_error(
                conn,
                "insert into storage.objects (bucket_id, name) values ('clip-renders', %s)",
                (f"{org_a}/p/c.mp4",),
            )
            as_user(conn, user_b)
            n = conn.execute("select count(*) from storage.objects").fetchone()[0]
            assert n == 0, n

        check("storage policies scope objects to the member's org folder", storage)

        def audio_tracks() -> None:
            as_user(conn, user_a)
            insert = (
                "insert into audio_tracks (organization_id, uploaded_by, title, storage_path, duration_seconds, "
                "rights_basis, rights_attested_by) values (%s, %s, 'Song', %s, %s, 'licensed', %s) returning id"
            )
            expect_error(conn, insert, (org_a, user_a, f"{org_b}/audio/s.mp3", 120, user_a))  # other org's folder
            expect_error(conn, insert, (org_b, user_a, f"{org_b}/audio/s.mp3", 120, user_a))  # not a member
            expect_error(conn, insert, (org_a, user_a, f"{org_a}/audio/s.mp3", 0, user_a), errors.CheckViolation)
            track = conn.execute(insert, (org_a, user_a, f"{org_a}/audio/s.mp3", 120, user_a)).fetchone()[0]
            conn.execute(
                "insert into storage.objects (bucket_id, name) values ('audio-tracks', %s)", (f"{org_a}/audio/s.mp3",)
            )
            expect_error(
                conn,
                "insert into storage.objects (bucket_id, name) values ('audio-tracks', %s)",
                (f"{org_b}/audio/s.mp3",),
            )
            as_user(conn, user_b)
            n = conn.execute("select count(*) from audio_tracks").fetchone()[0]
            assert n == 0, f"bob sees {n} of alice's tracks"
            deleted = conn.execute("delete from audio_tracks where id = %s returning id", (track,)).fetchall()
            assert deleted == [], "bob deleted alice's track"
            as_user(conn, user_a)
            assert conn.execute("delete from audio_tracks where id = %s returning id", (track,)).fetchall()

        check("audio tracks: org-scoped, attested, folder-checked, other orgs cannot see or delete", audio_tracks)

        def caption_templates() -> None:
            as_user(conn, user_a)
            style = '{"fontSize": 80}'
            tpl = conn.execute(
                "insert into caption_templates (organization_id, key, name, style) values (%s, 'mine-1', 'Mine', %s) returning id",
                (org_a, style),
            ).fetchone()[0]
            expect_error(  # system presets (no organization) cannot be created by users
                conn,
                "insert into caption_templates (organization_id, key, name, style) values (null, 'x', 'X', %s)",
                (style,),
            )
            system_deleted = conn.execute("delete from caption_templates where is_system returning id").fetchall()
            assert system_deleted == [], "user deleted a system preset"
            as_user(conn, user_b)
            assert conn.execute("select count(*) from caption_templates where id = %s", (tpl,)).fetchone()[0] == 0
            assert conn.execute("delete from caption_templates where id = %s returning id", (tpl,)).fetchall() == []
            as_user(conn, user_a)
            assert conn.execute("delete from caption_templates where id = %s returning id", (tpl,)).fetchall()

        check("caption templates: workspace-only, system presets untouchable", caption_templates)


        def scores() -> None:
            as_admin(conn)
            cand = conn.execute(
                "insert into highlight_candidates (organization_id, project_id, start_seconds, end_seconds, detector) "
                "values (%s, %s, 10, 40, 'test') returning id",
                (org_a, project_a["id"]),
            ).fetchone()[0]
            expect_error(
                conn,
                "insert into highlight_scores (organization_id, candidate_id, signal_type, availability, score, weight, effective_weight) "
                "values (%s, %s, 'replay_intensity', 'available', null, 0.3, 0)",
                (org_a, cand),
                errors.CheckViolation,
            )
            conn.execute(
                "insert into highlight_scores (organization_id, candidate_id, signal_type, availability, score, weight, effective_weight) "
                "values (%s, %s, 'replay_intensity', 'unavailable', null, 0.3, 0)",
                (org_a, cand),
            )
            as_user(conn, user_a)
            conn.execute(
                "update highlight_candidates set review_status = 'approved', reviewed_by = %s where id = %s",
                (user_a, cand),
            )
            expect_error(conn, "update highlight_candidates set final_score = 1 where id = %s", (cand,))

        check("scores: unavailable stays null; users can review but not rescore", scores)

        def clip_rules() -> None:
            as_user(conn, user_a)
            expect_error(
                conn,
                "insert into clips (organization_id, project_id, created_by, title, start_seconds, end_seconds, target_duration) "
                "values (%s, %s, %s, 'x', 0, 30, 20)",
                (org_a, project_a["id"], user_a),
                errors.CheckViolation,
            )
            expect_error(
                conn,
                "insert into clips (organization_id, project_id, created_by, title, start_seconds, end_seconds, target_duration, status) "
                "values (%s, %s, %s, 'x', 0, 30, 30, 'rendered')",
                (org_a, project_a["id"], user_a),
            )
            clip = conn.execute(
                "insert into clips (organization_id, project_id, created_by, title, start_seconds, end_seconds, target_duration) "
                "values (%s, %s, %s, 'x', 0, 30, 30) returning id",
                (org_a, project_a["id"], user_a),
            ).fetchone()[0]
            conn.execute(
                "update clips set audio = '{\"originalVolume\": 0.5}'::jsonb where id = %s", (clip,)
            )
            assert conn.execute("select audio->>'originalVolume' from clips where id = %s", (clip,)).fetchone()[0] == "0.5"
            conn.execute(
                "insert into captions (organization_id, clip_id, segment_index, start_seconds, end_seconds, text) "
                "values (%s, %s, 0, 0, 2, 'game speech'), (%s, %s, 1, 2, 4, 'Best moments')",
                (org_a, clip, org_a, clip),
            )
            conn.execute("update captions set voiceover = true where clip_id = %s and segment_index = 1", (clip,))
            flags = conn.execute(
                "select voiceover from captions where clip_id = %s order by segment_index", (clip,)
            ).fetchall()
            assert flags == [(False,), (True,)], flags

        check("clips: only 15/30/45/60 s targets; users cannot mark clips rendered; audio and per-caption voiceover are editable", clip_rules)

        def exports() -> None:
            as_user(conn, user_a)
            exp = conn.execute(
                "insert into exports (organization_id, requested_by, kind) values (%s, %s, 'batch_zip') returning id",
                (org_a, user_a),
            ).fetchone()[0]  # no project: an export may span projects
            clip = conn.execute("select id from clips where organization_id = %s limit 1", (org_a,)).fetchone()[0]
            conn.execute("insert into export_items (organization_id, export_id, clip_id) values (%s, %s, %s)", (org_a, exp, clip))
            expect_error(conn, "update exports set status = 'ready' where id = %s", (exp,))  # only the worker sets status
            as_user(conn, user_b)
            assert conn.execute("select count(*) from exports where id = %s", (exp,)).fetchone()[0] == 0
            expect_error(
                conn,
                "insert into export_items (organization_id, export_id, clip_id) values (%s, %s, %s)",
                (org_a, exp, clip),
            )

        check("exports: may span projects, org-scoped, status set by the worker only", exports)

        def updated_at() -> None:
            as_admin(conn)
            before = conn.execute("select updated_at from projects where id = %s", (project_a["id"],)).fetchone()[0]
            conn.execute("update projects set title = 'Again' where id = %s", (project_a["id"],))
            after = conn.execute("select updated_at from projects where id = %s", (project_a["id"],)).fetchone()[0]
            assert after >= before

        check("updated_at trigger fires", updated_at)


if __name__ == "__main__":
    sys.exit(main())
