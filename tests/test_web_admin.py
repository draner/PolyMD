"""End-to-end HTTP tests for Super-Admin console, Course Teacher console, Admin APIs, and webhooks."""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from polymd.config import (
    CourseAccessConfig,
    CourseEntry,
    LocalCourseSource,
    PlatformConfig,
    PolymdConfig,
    RuntimeSettings,
)
from polymd.web import create_app


class _ManualClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


_EXTERNAL_CDN_PATTERNS = (
    "cdn.tailwindcss.com",
    "cdn.jsdelivr.net",
    "unpkg.com",
    "fonts.googleapis.com",
    "cdnjs.cloudflare.com",
)


def _assert_no_external_cdns(html: str) -> None:
    for pattern in _EXTERNAL_CDN_PATTERNS:
        assert pattern not in html, f"Unexpected external CDN reference: {pattern}"
    assert not re.search(r'(?:src|href)=["\']https?://', html, re.IGNORECASE)


def _build_config(
    tmp_path: Path,
    courses: list[CourseEntry],
    *,
    default_language: str = "en",
) -> PolymdConfig:
    return PolymdConfig(
        platform=PlatformConfig(
            title="PolyMD Admin Portal",
            subtitle="Teaching Operations",
            default_language=default_language,  # type: ignore[arg-type]
            data_dir=str(tmp_path / "data"),
            sync_on_startup=False,
        ),
        courses=courses,
    )


def _dev_settings(tmp_path: Path) -> RuntimeSettings:
    return RuntimeSettings(
        env="development",
        cookie_secure=False,
        auth_secret_key="dev-secret-key-with-at-least-thirty-two-bytes!",
        polymd_admin_key="super-secret-admin",
        database_url=f"sqlite:///{(tmp_path / 'data' / 'admin.db').resolve().as_posix()}",
    )


def _write_course(
    tmp_path: Path,
    slug: str,
    *,
    title: str | None = None,
    language: str = "en",
    first_session_open: bool = True,
    include_second_session: bool = True,
    include_quiz: bool = True,
) -> Path:
    course_dir = tmp_path / f"course_{slug}"
    (course_dir / "s1").mkdir(parents=True, exist_ok=True)
    (course_dir / "s1" / "lesson.md").write_text(
        "---\ntitle: Intro\n---\n\n# Intro\n\nLesson 1 body.\n",
        encoding="utf-8",
    )
    (course_dir / "s1" / "solution.md").write_text(
        "---\ntitle: Solution 1\n---\n\n# Solution 1\n\nSecret solution.\n",
        encoding="utf-8",
    )
    if include_quiz:
        (course_dir / "s1" / "quiz.md").write_text(
            "---\n"
            'title: "Session 1 Quiz"\n'
            "single_attempt: false\n"
            "---\n\n"
            "#### Question 1: Status Code\n"
            "**Which status means OK?**\n"
            "- [ ] A) 200\n"
            "- [ ] B) 404\n\n"
            "> **Answer: A**\n"
            "> *Explanation:* HTTP 200 means OK.\n\n"
            "#### Question 2: Safe Method\n"
            "**Which method is safe?**\n"
            "- [ ] A) DELETE\n"
            "- [ ] B) GET\n\n"
            "> **Answer: B**\n"
            "> *Explanation:* GET is safe and idempotent.\n",
            encoding="utf-8",
        )

    sessions_yaml = [
        '  - id: "s1"',
        '    title: "Session One"',
        '    lesson: "s1/lesson.md"',
        '    solution: "s1/solution.md"',
    ]
    if include_quiz:
        sessions_yaml.append('    quiz: "s1/quiz.md"')

    if include_second_session:
        (course_dir / "s2").mkdir(parents=True, exist_ok=True)
        (course_dir / "s2" / "lesson.md").write_text(
            "---\ntitle: Deep Dive\n---\n\n# Deep Dive\n\nLesson 2 body.\n",
            encoding="utf-8",
        )
        sessions_yaml.extend(
            [
                '  - id: "s2"',
                '    title: "Session Two"',
                '    lesson: "s2/lesson.md"',
            ]
        )

    course_title = title or f"Course {slug}"
    manifest = "\n".join(
        [
            'schema_version: "1"',
            f'title: "{course_title}"',
            f"language: {language}",
            "defaults:",
            f"  first_session_open: {'true' if first_session_open else 'false'}",
            "  unlock_all: false",
            "sessions:",
            *sessions_yaml,
            "",
        ]
    )
    (course_dir / "course.yaml").write_text(manifest, encoding="utf-8")
    return course_dir


def _local_entry(
    slug: str,
    course_dir: Path,
    *,
    listed: bool = True,
    mode: str = "public",
    student_env: str | None = None,
    demo_env: str | None = None,
    teacher_env: str | None = None,
    webhook_env: str | None = None,
) -> CourseEntry:
    return CourseEntry(
        slug=slug,
        source=LocalCourseSource(type="local", path=str(course_dir), resolved_path=course_dir),
        listed=listed,
        access=CourseAccessConfig(
            mode=mode,  # type: ignore[arg-type]
            student_password_env=student_env,
            demo_password_env=demo_env,
            teacher_password_env=teacher_env,
        ),
        webhook_secret_env=webhook_env,
    )


def _login_super_admin(client: TestClient) -> None:
    resp = client.post(
        "/login",
        data={"password": "super-secret-admin"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def _login_course(client: TestClient, slug: str, password: str) -> None:
    resp = client.post(
        f"/c/{slug}/login",
        data={"password": password},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_super_admin_console_and_sync_api_auth_and_manifest_invalidation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ALPHA_TEACHER_PW", "alpha-teach")
    monkeypatch.setenv("ALPHA_DEMO_PW", "alpha-demo")
    monkeypatch.setenv("ALPHA_STUDENT_PW", "alpha-stud")

    alpha_dir = _write_course(tmp_path, "alpha", title="Alpha Original")
    hidden_dir = _write_course(tmp_path, "hidden-lab", title="Hidden Lab")
    config = _build_config(
        tmp_path,
        [
            _local_entry(
                "alpha",
                alpha_dir,
                listed=True,
                mode="password",
                student_env="ALPHA_STUDENT_PW",
                demo_env="ALPHA_DEMO_PW",
                teacher_env="ALPHA_TEACHER_PW",
            ),
            _local_entry("hidden-lab", hidden_dir, listed=False),
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)

    with TestClient(app) as client:
        # Unauthenticated: HTML redirects to /login, API returns 401
        assert client.get("/admin", follow_redirects=False).status_code == 303
        unauth_loc = client.get("/admin", follow_redirects=False).headers["location"]
        assert unauth_loc == "/login?next=/admin"
        assert client.post("/api/admin/sync/alpha").status_code == 401

        # Non-super-admin roles (teacher, demo, student) are denied with 403
        for pw in ("alpha-teach", "alpha-demo", "alpha-stud"):
            client.cookies.clear()
            _login_course(client, "alpha", pw)
            assert client.get("/admin", follow_redirects=False).status_code == 403
            assert client.post("/api/admin/sync/alpha").status_code == 403

        # Authenticate as super-admin
        client.cookies.clear()
        _login_super_admin(client)

        # Warm manifest cache with original title
        home_before = client.get("/c/alpha")
        assert home_before.status_code == 200
        assert "Alpha Original" in home_before.text

        # GET /admin displays BOTH listed and unlisted courses + metrics + no external CDNs
        admin_resp = client.get("/admin")
        assert admin_resp.status_code == 200
        _assert_no_external_cdns(admin_resp.text)
        assert "Alpha Original" in admin_resp.text
        assert "Hidden Lab" in admin_resp.text
        assert "Listed" in admin_resp.text
        assert "Unlisted" in admin_resp.text
        assert 'aria-live="polite"' in admin_resp.text

        # Update course.yaml on disk; cached manifest still serves old title until sync invalidates it
        updated_yaml = (alpha_dir / "course.yaml").read_text(encoding="utf-8").replace(
            "Alpha Original",
            "Alpha Updated",
        )
        (alpha_dir / "course.yaml").write_text(updated_yaml, encoding="utf-8")

        # Unknown slug returns 404
        assert client.post("/api/admin/sync/does-not-exist").status_code == 404

        # Manual sync succeeds and invalidates cached manifest
        sync_resp = client.post("/api/admin/sync/alpha")
        assert sync_resp.status_code == 200
        sync_data = sync_resp.json()
        assert sync_data["course_slug"] == "alpha"
        assert sync_data["source_type"] == "local"
        assert sync_data["status"] == "local"
        assert sync_data["synced_at"] is not None

        home_after = client.get("/c/alpha")
        assert home_after.status_code == 200
        assert "Alpha Updated" in home_after.text

        # Admin page now reflects persisted sync state
        admin_after = client.get("/admin")
        assert admin_after.status_code == 200
        assert "Local" in admin_after.text


def test_platform_admin_uses_swiss_academic_studio_shell_and_assets(
    tmp_path: Path,
) -> None:
    alpha_dir = _write_course(tmp_path, "alpha-sas", title="Alpha Studio")
    config = _build_config(tmp_path, [_local_entry("alpha-sas", alpha_dir)])
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)

    with TestClient(app) as client:
        _login_super_admin(client)
        resp = client.get("/admin")
        assert resp.status_code == 200
        html = resp.text
        _assert_no_external_cdns(html)
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html, re.IGNORECASE)
        assert "/static/css/admin.css" in html
        assert "/static/js/ui-feedback.js" in html
        assert "/static/js/topbar.js" in html
        assert "/static/js/admin-platform.js" in html
        assert "sas-topbar" in html
        assert "sas-kpi-grid" in html
        assert "sas-table" in html
        assert "studio-subbar" not in html
        assert "studio-role-badge" not in html
        assert "tailwind.min.css" not in html
        assert "polymd.css" not in html
        assert "alpine.min.js" not in html
        assert "mermaid.min.js" not in html
        assert "katex.min.js" not in html
        assert "polymd-admin-shell" not in html
        assert "polymd-metrics-grid" not in html
        assert "polymd-table" not in html
        assert 'id="sas-toast-region"' in html
        assert 'id="sas-alert-region"' in html

        js_resp = client.get("/static/js/admin-platform.js")
        assert js_resp.status_code == 200
        assert "PolyMDFeedback" in js_resp.text


def test_webhook_sync_signature_verification_rate_limit_and_manifest_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "wh-super-secret-value-123"
    monkeypatch.setenv("COURSE_WH_SECRET", secret)

    wh_dir = _write_course(tmp_path, "wh-course", title="Before Webhook")
    no_secret_dir = _write_course(tmp_path, "no-secret", title="No Secret")
    clock = _ManualClock()
    config = _build_config(
        tmp_path,
        [
            _local_entry("wh-course", wh_dir, webhook_env="COURSE_WH_SECRET"),
            _local_entry("no-secret", no_secret_dir, webhook_env=None),
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), now_fn=clock, run_startup_sync=False)
    body = b'{"ref":"refs/heads/main"}'
    sig_hex = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

    with TestClient(app) as client:
        # Unknown course -> 404
        assert (
            client.post("/api/webhooks/sync/unknown", content=body).status_code == 404
        )

        # Unconfigured secret -> 403
        assert (
            client.post("/api/webhooks/sync/no-secret", content=body).status_code == 403
        )

        # Missing or invalid signature -> 401
        assert (
            client.post("/api/webhooks/sync/wh-course", content=body).status_code == 401
        )
        assert (
            client.post(
                "/api/webhooks/sync/wh-course",
                content=body,
                headers={"X-Hub-Signature-256": "sha256=deadbeef"},
            ).status_code
            == 401
        )

        # Warm manifest cache with initial title
        assert "Before Webhook" in client.get("/c/wh-course").text

        # Update course.yaml on disk
        updated = (wh_dir / "course.yaml").read_text(encoding="utf-8").replace(
            "Before Webhook", "After Webhook Hub"
        )
        (wh_dir / "course.yaml").write_text(updated, encoding="utf-8")

        # Valid X-Hub-Signature-256 syncs and invalidates cache
        resp_hub = client.post(
            "/api/webhooks/sync/wh-course",
            content=body,
            headers={
                "X-Hub-Signature-256": f"sha256={sig_hex}",
                "Content-Type": "application/json",
            },
        )
        assert resp_hub.status_code == 200
        assert resp_hub.json()["course_slug"] == "wh-course"
        assert resp_hub.json()["status"] == "local"
        assert "After Webhook Hub" in client.get("/c/wh-course").text

        # Valid X-Forgejo-Signature (bare hex) also works
        resp_forgejo = client.post(
            "/api/webhooks/sync/wh-course",
            content=body,
            headers={"X-Forgejo-Signature": sig_hex},
        )
        assert resp_forgejo.status_code == 200

        # Valid Authorization: Bearer also works
        resp_bearer = client.post(
            "/api/webhooks/sync/wh-course",
            content=body,
            headers={"Authorization": f"Bearer {secret}"},
        )
        assert resp_bearer.status_code == 200

        # Exceed webhook rate limit (default 30/60s; 5 requests already used above)
        for _ in range(25):
            assert (
                client.post(
                    "/api/webhooks/sync/wh-course",
                    content=body,
                    headers={"Authorization": f"Bearer {secret}"},
                ).status_code
                == 200
            )
        limited = client.post(
            "/api/webhooks/sync/wh-course",
            content=body,
            headers={"Authorization": f"Bearer {secret}"},
        )
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) >= 1

        # After window passes, requests succeed again
        clock.advance(61.0)
        after_window = client.post(
            "/api/webhooks/sync/wh-course",
            content=body,
            headers={"Authorization": f"Bearer {secret}"},
        )
        assert after_window.status_code == 200


def test_course_admin_console_access_isolation_and_french_a11y(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("A_TEACH", "a-teach")
    monkeypatch.setenv("A_DEMO", "a-demo")
    monkeypatch.setenv("A_STUD", "a-stud")
    monkeypatch.setenv("B_TEACH", "b-teach")

    course_a_dir = _write_course(tmp_path, "course-a", title="Cours Alpha", language="fr")
    course_b_dir = _write_course(tmp_path, "course-b", title="Course Beta", language="en")
    config = _build_config(
        tmp_path,
        [
            _local_entry(
                "course-a",
                course_a_dir,
                mode="password",
                student_env="A_STUD",
                demo_env="A_DEMO",
                teacher_env="A_TEACH",
            ),
            _local_entry(
                "course-b",
                course_b_dir,
                mode="public",
                teacher_env="B_TEACH",
            ),
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)

    with TestClient(app) as client:
        # Unknown course -> 404
        assert client.get("/c/nonexistent/admin").status_code == 404

        # Unauthenticated -> 303 redirect to course login
        unauth = client.get("/c/course-a/admin", follow_redirects=False)
        assert unauth.status_code == 303
        assert unauth.headers["location"] == "/c/course-a/login?next=/c/course-a/admin"

        # Demo and student on course-a -> 403
        _login_course(client, "course-a", "a-demo")
        assert client.get("/c/course-a/admin", follow_redirects=False).status_code == 403

        client.cookies.clear()
        _login_course(client, "course-a", "a-stud")
        assert client.get("/c/course-a/admin", follow_redirects=False).status_code == 403

        # Teacher of course-b is denied on course-a (redirect to login, no access)
        client.cookies.clear()
        _login_course(client, "course-b", "b-teach")
        cross_resp = client.get("/c/course-a/admin", follow_redirects=False)
        assert cross_resp.status_code == 303
        assert cross_resp.headers["location"] == "/c/course-a/login?next=/c/course-a/admin"

        # Teacher of course-a gets 200 with FR UI, Drip matrix, quiz stats, zero CDNs
        _login_course(client, "course-a", "a-teach")
        ok_resp = client.get("/c/course-a/admin")
        assert ok_resp.status_code == 200
        _assert_no_external_cdns(ok_resp.text)
        assert '<html lang="fr"' in ok_resp.text
        assert "Matrice de diffusion progressive" in ok_resp.text
        assert "Tout déverrouiller" in ok_resp.text
        assert "Tout verrouiller" in ok_resp.text
        assert "Mode examen" in ok_resp.text
        assert "Exporter CSV" in ok_resp.text
        assert 'aria-live="polite"' in ok_resp.text
        assert 'data-drip-toggle' in ok_resp.text
        assert 'href="/api/c/course-a/admin/quiz/export.csv"' in ok_resp.text
        assert 'href="/api/c/course-a/admin/drip/export"' in ok_resp.text

        # Super-admin can also access course-a admin
        client.cookies.clear()
        _login_super_admin(client)
        sa_resp = client.get("/c/course-a/admin")
        assert sa_resp.status_code == 200
        assert "Matrice de diffusion progressive" in sa_resp.text


def test_course_admin_drip_bulk_export_import_sync_and_csv_apis(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("A_TEACH", "a-teach")
    monkeypatch.setenv("A_DEMO", "a-demo")
    monkeypatch.setenv("A_STUD", "a-stud")
    monkeypatch.setenv("B_TEACH", "b-teach")
    monkeypatch.setenv("B_STUD", "b-stud")

    course_a_dir = _write_course(tmp_path, "course-a", title="Alpha v1")
    course_b_dir = _write_course(tmp_path, "course-b", title="Beta v1")
    config = _build_config(
        tmp_path,
        [
            _local_entry(
                "course-a",
                course_a_dir,
                mode="password",
                student_env="A_STUD",
                demo_env="A_DEMO",
                teacher_env="A_TEACH",
            ),
            _local_entry(
                "course-b",
                course_b_dir,
                mode="password",
                student_env="B_STUD",
                teacher_env="B_TEACH",
            ),
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)

    with TestClient(app) as client:
        # Unauthenticated API calls -> 401
        assert (
            client.post(
                "/api/c/course-a/admin/toggle",
                json={"session_id": "s1", "content_type": "solution", "is_visible": True},
            ).status_code
            == 401
        )
        assert client.post("/api/c/course-a/admin/unlock-all").status_code == 401
        assert client.post("/api/c/course-a/admin/lock-all").status_code == 401
        assert client.post("/api/c/course-a/admin/exam-mode").status_code == 401
        assert client.get("/api/c/course-a/admin/drip/export").status_code == 401
        assert client.post("/api/c/course-a/admin/drip/import", json={"matrix": {}}).status_code == 401
        assert client.post("/api/c/course-a/admin/sync").status_code == 401
        assert client.get("/api/c/course-a/admin/quiz/export.csv").status_code == 401

        # Demo, student, and teacher of course-b are all denied on course-a APIs
        _login_course(client, "course-a", "a-demo")
        assert client.post("/api/c/course-a/admin/unlock-all").status_code == 403
        assert client.get("/api/c/course-a/admin/quiz/export.csv").status_code == 403

        client.cookies.clear()
        _login_course(client, "course-a", "a-stud")
        assert client.post("/api/c/course-a/admin/exam-mode").status_code == 403
        # Submit a quiz as student on course-a for later CSV export check
        quiz_resp = client.post(
            "/api/c/course-a/quiz/submit",
            json={"session_id": "s1", "student_name": "Élodie Martin", "answers": {"1": "A", "2": "B"}},
        )
        assert quiz_resp.status_code == 200

        client.cookies.clear()
        _login_course(client, "course-b", "b-teach")
        assert client.post("/api/c/course-a/admin/lock-all").status_code == 401
        assert client.get("/api/c/course-a/admin/quiz/export.csv").status_code == 401
        # Record a quiz submission in course-b (super-admin submits) to prove CSV scoping
        _login_super_admin(client)
        assert (
            client.post(
                "/api/c/course-b/quiz/submit",
                json={"session_id": "s1", "student_name": "Other Student", "answers": {"1": "A", "2": "A"}},
            ).status_code
            == 200
        )

        # Authenticate as teacher of course-a
        client.cookies.clear()
        _login_course(client, "course-a", "a-teach")

        # Toggle solution visible
        toggle_resp = client.post(
            "/api/c/course-a/admin/toggle",
            json={"session_id": "s1", "content_type": "solution", "is_visible": True},
        )
        assert toggle_resp.status_code == 200
        assert toggle_resp.json()["is_visible"] is True
        assert toggle_resp.json()["session_id"] == "s1"
        assert toggle_resp.json()["content_type"] == "solution"
        assert toggle_resp.json()["summary"]["unlocked"] >= 1

        # Invalid session / content type
        assert (
            client.post(
                "/api/c/course-a/admin/toggle",
                json={"session_id": "missing", "content_type": "lesson", "is_visible": True},
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/c/course-a/admin/toggle",
                json={"session_id": "s1", "content_type": "invalid", "is_visible": True},
            ).status_code
            == 400
        )

        # Bulk unlock-all
        unlock_resp = client.post("/api/c/course-a/admin/unlock-all")
        assert unlock_resp.status_code == 200
        assert unlock_resp.json()["summary"]["percentage"] == 100.0

        # Bulk exam-mode (only quiz visible)
        exam_resp = client.post("/api/c/course-a/admin/exam-mode")
        assert exam_resp.status_code == 200
        matrix = exam_resp.json()["matrix"]
        assert matrix["s1"]["quiz"] is True
        assert matrix["s1"]["lesson"] is False
        assert matrix["s1"]["solution"] is False
        assert matrix["s2"]["lesson"] is False

        # Bulk lock-all
        lock_resp = client.post("/api/c/course-a/admin/lock-all")
        assert lock_resp.status_code == 200
        assert lock_resp.json()["summary"]["unlocked"] == 0

        # JSON export & import (foreign course_slug ignored, scoped strictly to course-a)
        export_resp = client.get("/api/c/course-a/admin/drip/export")
        assert export_resp.status_code == 200
        exported = export_resp.json()
        assert exported["course_slug"] == "course-a"
        assert exported["matrix"]["s1"]["lesson"] is False

        import_payload = {
            "course_slug": "foreign-course",
            "matrix": {"s1": {"lesson": True, "solution": False}, "s2": {"lesson": True}},
        }
        import_resp = client.post("/api/c/course-a/admin/drip/import", json=import_payload)
        assert import_resp.status_code == 200
        assert import_resp.json()["matrix"]["s1"]["lesson"] is True
        assert import_resp.json()["matrix"]["s2"]["lesson"] is True

        # Invalid JSON import -> 400
        bad_import = client.post(
            "/api/c/course-a/admin/drip/import",
            json={"matrix": {"s1": {"bogus": True}}},
        )
        assert bad_import.status_code == 400

        # Unconfigured content_type on a valid session -> 400 (no orphan row written)
        unconfigured_toggle = client.post(
            "/api/c/course-a/admin/toggle",
            json={"session_id": "s2", "content_type": "solution", "is_visible": True},
        )
        assert unconfigured_toggle.status_code == 400
        assert "solution" not in client.get("/api/c/course-a/admin/drip/export").json()["matrix"].get("s2", {})

        # Import with unknown session_id or unconfigured content_type -> 400 (atomic, no orphans)
        unknown_session_import = client.post(
            "/api/c/course-a/admin/drip/import",
            json={"matrix": {"s1": {"lesson": False}, "ghost": {"lesson": True}}},
        )
        assert unknown_session_import.status_code == 400
        assert "ghost" not in client.get("/api/c/course-a/admin/drip/export").json()["matrix"]
        assert client.get("/api/c/course-a/admin/drip/export").json()["matrix"]["s1"]["lesson"] is True

        unconfigured_import = client.post(
            "/api/c/course-a/admin/drip/import",
            json={"matrix": {"s2": {"solution": True}}},
        )
        assert unconfigured_import.status_code == 400
        assert "solution" not in client.get("/api/c/course-a/admin/drip/export").json()["matrix"].get("s2", {})

        # Course sync invalidates manifest cache
        assert "Alpha v1" in client.get("/c/course-a").text
        (course_a_dir / "course.yaml").write_text(
            (course_a_dir / "course.yaml").read_text(encoding="utf-8").replace("Alpha v1", "Alpha v2"),
            encoding="utf-8",
        )
        sync_resp = client.post("/api/c/course-a/admin/sync")
        assert sync_resp.status_code == 200
        assert sync_resp.json()["course_slug"] == "course-a"
        assert sync_resp.json()["status"] == "local"
        assert "Alpha v2" in client.get("/c/course-a").text

        # CSV export: correct content-type, attachment disposition, UTF-8, scoped strictly to course-a
        csv_resp = client.get("/api/c/course-a/admin/quiz/export.csv")
        assert csv_resp.status_code == 200
        assert csv_resp.headers["content-type"].startswith("text/csv")
        assert "charset=utf-8" in csv_resp.headers["content-type"].lower()
        assert "attachment" in csv_resp.headers["content-disposition"]
        assert "course-a-quiz-submissions.csv" in csv_resp.headers["content-disposition"]

        rows = list(csv.DictReader(io.StringIO(csv_resp.content.decode("utf-8"))))
        assert len(rows) == 1
        assert rows[0]["course_slug"] == "course-a"
        assert rows[0]["student_name"] == "Élodie Martin"
        assert rows[0]["percentage"] == "100.0"

        # Filtered CSV export with non-matching quiz_id returns header only
        empty_csv_resp = client.get("/api/c/course-a/admin/quiz/export.csv?quiz_id=s2")
        assert empty_csv_resp.status_code == 200
        empty_rows = list(csv.DictReader(io.StringIO(empty_csv_resp.content.decode("utf-8"))))
        assert empty_rows == []

        # Teacher console renders recorded submission stats & answers
        console_resp = client.get("/c/course-a/admin")
        assert console_resp.status_code == 200
        assert "Élodie Martin" in console_resp.text
        assert "100.0%" in console_resp.text

        # Confirm valid JSON shape on drip export even with pretty whitespace
        assert json.loads(client.get("/api/c/course-a/admin/drip/export").text)["matrix"]["s1"]["lesson"] is True


def _write_rich_course(tmp_path: Path, slug: str, *, language: str = "en") -> Path:
    course_dir = tmp_path / f"rich_{slug}"
    (course_dir / "s1").mkdir(parents=True, exist_ok=True)
    (course_dir / "s1" / "lesson.md").write_text(
        "---\ntitle: Intro\n---\n\n# Intro\n\nBody.\n",
        encoding="utf-8",
    )
    (course_dir / "s1" / "slides.html").write_text(
        "<!DOCTYPE html><html><body><h1>Slides</h1></body></html>",
        encoding="utf-8",
    )
    (course_dir / "s1" / "lab.md").write_text(
        "---\ntitle: Lab 1\n---\n\n# Lab 1\n",
        encoding="utf-8",
    )
    (course_dir / "s1" / "quiz.md").write_text(
        "---\n"
        'title: "Session 1 Practice Quiz"\n'
        "single_attempt: false\n"
        "---\n\n"
        "#### Question 1: HTTP OK\n"
        "**Which status code means OK?**\n"
        "- [ ] A) 200\n"
        "- [ ] B) 301\n"
        "- [ ] C) 404\n"
        "- [ ] D) 500\n\n"
        "> **Answer: A**\n"
        "> *Explanation:* 200 OK.\n\n"
        "#### Question 2: Safe Method\n"
        "**Which method is safe?**\n"
        "- [ ] A) DELETE\n"
        "- [ ] B) GET\n"
        "- [ ] C) POST\n"
        "- [ ] D) PATCH\n\n"
        "> **Answer: B**\n"
        "> *Explanation:* GET is safe.\n",
        encoding="utf-8",
    )
    (course_dir / "s1" / "solution.md").write_text(
        "---\ntitle: Solution 1\n---\n\n# Solution 1\n",
        encoding="utf-8",
    )

    (course_dir / "s2").mkdir(parents=True, exist_ok=True)
    (course_dir / "s2" / "lesson.md").write_text(
        "---\ntitle: Deep Dive\n---\n\n# Deep Dive\n",
        encoding="utf-8",
    )
    (course_dir / "s2" / "quiz.md").write_text(
        "---\n"
        'title: "Session 2 Quiz"\n'
        "single_attempt: false\n"
        "---\n\n"
        "#### Question 1: Idempotency\n"
        "**Which method is idempotent?**\n"
        "- [ ] A) POST\n"
        "- [ ] B) PUT\n"
        "- [ ] C) CONNECT\n"
        "- [ ] D) NONE\n\n"
        "> **Answer: B**\n"
        "> *Explanation:* PUT is idempotent.\n",
        encoding="utf-8",
    )

    reports_dir = course_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "README.md").write_text(
        "---\n"
        'cohort: "2026"\n'
        'date: "2026-06-01"\n'
        "max_score: 20\n"
        "criteria:\n"
        '  - key: "arch"\n'
        '    label: "Architecture"\n'
        "    max: 10\n"
        '  - key: "tests"\n'
        '    label: "Tests"\n'
        "    max: 10\n"
        "---\n\n"
        "# Cohort Summary\n",
        encoding="utf-8",
    )
    (reports_dir / "report_team_alpha.md").write_text(
        "---\n"
        'id: "team-alpha"\n'
        'name: "Team Alpha"\n'
        'subtitle: "API Security"\n'
        "members:\n"
        '  - "Martin Élodie"\n'
        "scores:\n"
        "  arch: 9\n"
        "  tests: 8.5\n"
        "bonus: 0\n"
        "---\n\n"
        "# Team Alpha\n\nSolid engineering.\n",
        encoding="utf-8",
    )

    manifest = "\n".join(
        [
            'schema_version: "1"',
            f'title: "Rich Course {slug}"',
            f"language: {language}",
            "defaults:",
            "  first_session_open: true",
            "  unlock_all: false",
            "sessions:",
            '  - id: "s1"',
            '    title: "Session One"',
            '    lesson: "s1/lesson.md"',
            '    slides:',
            '      html: "s1/slides.html"',
            '    lab: "s1/lab.md"',
            '    quiz: "s1/quiz.md"',
            '    solution: "s1/solution.md"',
            '  - id: "s2"',
            '    title: "Session Two"',
            '    lesson: "s2/lesson.md"',
            '    quiz: "s2/quiz.md"',
            "assessments:",
            "  reports:",
            '    dir: "reports"',
            '    title: "Cohort Reports"',
            "",
        ]
    )
    (course_dir / "course.yaml").write_text(manifest, encoding="utf-8")
    return course_dir


def test_course_admin_v02_kpis_drip_pills_analytics_tabs_exports_and_delete_modal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("R_TEACH", "r-teach")
    monkeypatch.setenv("R_STUD", "r-stud")

    course_dir = _write_rich_course(tmp_path, "studio", language="en")
    config = _build_config(
        tmp_path,
        [
            _local_entry(
                "studio",
                course_dir,
                mode="password",
                student_env="R_STUD",
                teacher_env="R_TEACH",
            ),
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)

    with TestClient(app) as client:
        # Submit multi-attempt practice quiz as Élodie Martin (50% then 100%)
        _login_course(client, "studio", "r-stud")
        r1 = client.post(
            "/api/c/studio/quiz/submit",
            json={
                "session_id": "s1",
                "student_name": "Élodie Martin",
                "answers": {"1": "A", "2": "C"},
            },
        )
        assert r1.status_code == 200
        r2 = client.post(
            "/api/c/studio/quiz/submit",
            json={
                "session_id": "s1",
                "student_name": "Élodie Martin",
                "answers": {"1": "A", "2": "B"},
            },
        )
        assert r2.status_code == 200

        # Submit one attempt with an unanswered question as Bob Lee
        r3 = client.post(
            "/api/c/studio/quiz/submit",
            json={
                "session_id": "s1",
                "student_name": "Bob Lee",
                "answers": {"1": "D"},
            },
        )
        assert r3.status_code == 200

        # Insert an archived quiz submission directly via quiz_repo
        app.state.polymd.quiz_repo.create_submission(
            course_slug="studio",
            student_name="Élodie Martin",
            quiz_id="legacy-q0",
            is_single_attempt=False,
            score=1.0,
            total=1.0,
            percentage=100.0,
            answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
        )

        # Authenticate as teacher
        client.cookies.clear()
        _login_course(client, "studio", "r-teach")

        # Default view (aggregation=best)
        resp = client.get("/c/studio/admin")
        assert resp.status_code == 200
        html = resp.text
        _assert_no_external_cdns(html)
        # Zero inline <script> blocks (external /static/js/admin-course.js only)
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html, re.IGNORECASE)
        assert 'src="/static/js/admin-course.js"' in html
        assert 'aria-live="polite"' in html

        # 1. 4 top KPI summary cards (.sas-kpi-grid)
        assert "sas-kpi-grid" in html
        assert "data-kpi-sessions" in html
        assert "data-kpi-students" in html
        assert "data-kpi-submissions" in html
        assert "data-kpi-drip-pct" in html
        assert ">2<" in html  # 2 sessions & 2 distinct students
        assert ">4<" in html  # 4 total submissions

        # 2. Color-coded Drip Content pills + direct slide projection link + bulk presets
        assert "sas-drip-pill" in html
        assert "data-drip-toggle" in html
        assert "data-drip-row-toggle" in html
        assert "is-on-lesson" in html
        assert "is-off" in html
        assert 'href="/c/studio/slides/s1"' in html
        assert "Unlock all" in html
        assert "Exam mode" in html
        assert "Lock all" in html
        assert 'href="/api/c/studio/admin/drip/export"' in html
        assert "data-admin-drip-import-form" in html

        # 3. Global Score Aggregation Policy selector + 3 accessible tabs
        assert 'data-aggregation-select' in html
        assert 'value="best"' in html
        assert 'value="latest"' in html
        assert 'value="first"' in html
        assert 'role="tablist"' in html
        assert html.count('role="tab"') >= 6
        assert 'id="admin-tab-quiz"' in html
        assert 'id="admin-tab-gradebook"' in html
        assert 'id="admin-tab-submissions"' in html
        assert 'id="admin-panel-quiz"' in html
        assert 'id="admin-panel-gradebook"' in html
        assert 'id="admin-panel-submissions"' in html

        # By Quiz split master-detail drilldown + archived quiz badge + distractors
        assert "sas-split-5-7" in html
        assert "legacy-q0" in html
        assert "Archived" in html
        assert "sas-bar-row" in html
        assert "Unanswered" in html or "unanswered" in html.lower()
        assert "A:" in html and "B:" in html and "C:" in html and "D:" in html

        # Gradebook matrix: Normalized Student Key, Cohort Report, archived col, Excel FR, exports
        assert "elodie martin" in html
        assert "bob lee" in html
        assert "17.5" in html  # Cohort Report score (9 + 8.5)
        assert "Cohort report" in html
        assert "data-gb-search" in html
        assert "data-excel-fr-toggle" in html
        assert 'href="/api/c/studio/admin/export/gradebook.csv?aggregation=best"' in html
        assert 'href="/api/c/studio/admin/export/quiz.csv?quiz_id=s1&amp;aggregation=best"' in html
        assert 'href="/api/c/studio/admin/export/analytics.json?aggregation=best"' in html
        assert 'href="/api/c/studio/admin/quiz/export.csv"' in html

        # Submissions tab + accessible delete modal (NO score edit, NO bulk wipe)
        assert "data-sub-filter" in html
        assert "data-delete-submission-btn" in html
        assert 'role="dialog"' in html
        assert 'aria-modal="true"' in html
        assert "delete-submission-modal" in html
        assert "edit-score" not in html.lower()
        assert "bulk-delete" not in html.lower()
        assert "wipe" not in html.lower()
        assert "purge" not in html.lower()

        # Aggregation switching via query param reflects server-side policy
        resp_first = client.get("/c/studio/admin?aggregation=first")
        assert resp_first.status_code == 200
        first_html = resp_first.text
        assert 'value="first" selected' in first_html
        assert 'href="/api/c/studio/admin/export/gradebook.csv?aggregation=first"' in first_html
        assert "50.0%" in first_html  # Élodie's first attempt was 1/2 (50.0%)

        # Invalid aggregation policy returns 400
        assert client.get("/c/studio/admin?aggregation=invalid").status_code == 400

        # Dedicated JS asset served offline with key handlers
        js_resp = client.get("/static/js/admin-course.js")
        assert js_resp.status_code == 200
        js = js_resp.text
        assert "/api/c/" not in js or "admin/analytics" in js
        assert "DELETE" in js
        assert "Escape" in js
        assert "delimiter=semicolon" in js or "semicolon" in js
        assert "bom" in js
        assert "data-drip-progress-pill" in js
        assert "edit-score" not in js.lower()
        assert "bulk-delete" not in js.lower()


def test_course_admin_submissions_not_capped_at_50(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CAP_TEACH", "cap-teach")
    monkeypatch.setenv("CAP_STUD", "cap-stud")
    course_dir = _write_course(tmp_path, "cap-course", title="Cap Course", language="en")
    config = _build_config(
        tmp_path,
        [
            _local_entry(
                "cap-course",
                course_dir,
                mode="password",
                student_env="CAP_STUD",
                teacher_env="CAP_TEACH",
            ),
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)

    with TestClient(app) as client:
        for idx in range(55):
            app.state.polymd.quiz_repo.create_submission(
                course_slug="cap-course",
                student_name=f"Student {idx:02d}",
                quiz_id="s1",
                is_single_attempt=False,
                score=1.0,
                total=2.0,
                percentage=50.0,
                answers_json={"selected": {"1": "A"}, "correct": {"1": True, "2": False}},
            )
        _login_course(client, "cap-course", "cap-teach")
        resp = client.get("/c/cap-course/admin")
        assert resp.status_code == 200
        assert "Student 00" in resp.text
        assert "Student 54" in resp.text
        assert resp.text.count("data-delete-submission-btn") == 55


def test_admin_tablist_skips_global_keyboard_handler_and_dead_drip_handlers_removed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import subprocess

    monkeypatch.setenv("TAB_TEACH", "tab-teach")
    course_dir = _write_course(tmp_path, "tab-course", include_quiz=False)
    config = _build_config(
        tmp_path,
        [_local_entry("tab-course", course_dir, mode="public", teacher_env="TAB_TEACH")],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        _login_course(client, "tab-course", "tab-teach")
        resp = client.get("/c/tab-course/admin")
        assert resp.status_code == 200
        assert "data-custom-tablist" in resp.text

        # When there are no quizzes, Detailed Quiz CSV link must NOT carry a navigating href.
        assert 'data-export-quiz' in resp.text
        assert 'href="/api/c/tab-course/admin/export/quiz.csv?quiz_id=' not in resp.text
        assert 'aria-disabled="true"' in resp.text

    # Dead legacy Drip handlers must be removed from polymd.js.
    polymd_js = Path("src/polymd/web/static/js/polymd.js").read_text(encoding="utf-8")
    assert "applyDripMatrixToDom" not in polymd_js
    assert "data-drip-bulk" not in polymd_js
    assert "data-drip-import-form" not in polymd_js
    assert 'querySelectorAll("[data-drip-toggle]")' not in polymd_js

    # Verify initAccessibleTabs skips [data-custom-tablist] / [data-course-admin] tablists.
    node_script = """
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync('src/polymd/web/static/js/polymd.js', 'utf8');

function makeTablist(opts) {
  const listeners = [];
  const tabs = [{ focusCalled: 0, focus() { this.focusCalled++; } }, { focusCalled: 0, focus() { this.focusCalled++; } }, { focusCalled: 0, focus() { this.focusCalled++; } }];
  return {
    tabs,
    listeners,
    hasAttribute(name) { return Boolean(opts.attrs && opts.attrs[name]); },
    closest(sel) {
      if (opts.insideCourseAdmin && sel.includes('data-course-admin')) return {};
      if (opts.insideAdminAnalytics && sel.includes('data-admin-analytics')) return {};
      return null;
    },
    querySelectorAll(sel) { return sel === '[role="tab"]' ? tabs : []; },
    addEventListener(type, fn) { listeners.push({ type, fn }); },
  };
}

const adminTablist = makeTablist({ attrs: { 'data-custom-tablist': true }, insideCourseAdmin: true });
const studentTablist = makeTablist({ attrs: {} });
let domLoaded = null;

const doc = {
  activeElement: studentTablist.tabs[0],
  documentElement: { setAttribute() {}, getAttribute() { return null; } },
  addEventListener(ev, fn) { if (ev === 'DOMContentLoaded') domLoaded = fn; },
  querySelectorAll(sel) {
    if (sel === '[role="tablist"]') return [adminTablist, studentTablist];
    return [];
  },
  querySelector() { return null; },
  getElementById() { return null; },
};

vm.runInNewContext(code, {
  document: doc,
  window: { addEventListener() {}, matchMedia: () => ({ matches: false }), localStorage: { getItem() { return null; }, setItem() {} } },
  navigator: {},
  CSS: { escape: (s) => s },
  URL,
  URLSearchParams,
  console,
  setTimeout,
  clearTimeout,
});
domLoaded();

if (adminTablist.listeners.length !== 0) {
  console.error('FAIL: admin tablist got keydown listener from polymd.js');
  process.exit(1);
}
if (studentTablist.listeners.length !== 1) {
  console.error('FAIL: student tablist should have 1 listener, got ' + studentTablist.listeners.length);
  process.exit(1);
}
studentTablist.listeners[0].fn({ key: 'ArrowRight', preventDefault() {} });
if (studentTablist.tabs[1].focusCalled !== 1) {
  console.error('FAIL: student tablist ArrowRight did not focus tab 1');
  process.exit(1);
}
console.log('OK');
"""
    proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"node failed: {proc.stderr or proc.stdout}"


def test_admin_course_js_resyncs_gradebook_head_and_disables_quiz_csv_without_quiz() -> None:
    import subprocess

    admin_js = Path("src/polymd/web/static/js/admin-course.js").read_text(encoding="utf-8")
    assert "data-gb-table-head" in admin_js
    assert 'removeAttribute("href")' in admin_js

    node_script = """
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync('src/polymd/web/static/js/admin-course.js', 'utf8');

function mkNode(tag) {
  const attrs = {};
  const children = [];
  let text = '';
  return {
    tagName: tag.toUpperCase(),
    className: '',
    hidden: false,
    disabled: false,
    children,
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; },
    removeAttribute(k) { delete attrs[k]; },
    hasAttribute(k) { return Object.prototype.hasOwnProperty.call(attrs, k); },
    appendChild(child) { children.push(child); return child; },
    addEventListener() {},
    get textContent() {
      if (children.length) {
        return children.map((c) => c.textContent || '').join('');
      }
      return text;
    },
    set textContent(v) {
      text = String(v);
      children.length = 0;
    },
  };
}

const gbHead = mkNode('thead');
const gbBody = mkNode('tbody');
const quizLink = mkNode('a');
quizLink.setAttribute('href', '/api/c/demo/admin/export/quiz.csv?quiz_id=old-q');
const nodes = {
  '[data-gb-table-head]': gbHead,
  '[data-gb-table-body]': gbBody,
  '[data-export-quiz]': quizLink,
};

const root = {
  getAttribute(k) {
    if (k === 'data-analytics-url') return '/api/c/demo/admin/analytics';
    if (k === 'data-export-quiz-url') return '/api/c/demo/admin/export/quiz.csv';
    if (k === 'data-selected-quiz') return 'archived-q1';
    if (k === 'data-has-cohort') return 'false';
    if (k === 'data-i18n') return JSON.stringify({ student_column: 'Student', archived_short: 'arch.', gb_completed_col: 'Completed', gb_avg_attempted_col: 'Avg (att.)', gb_avg_all_col: 'Avg (all)' });
    return null;
  },
  querySelector(sel) { return nodes[sel] || null; },
  querySelectorAll() { return []; },
};

let domLoaded = null;
const payload = {
  aggregation: 'best',
  summary: { distinct_students: 0, total_submissions: 0, active_quiz_count: 0 },
  quizzes: [],
  gradebook: { quizzes: [{ quiz_id: 's1', archived: false }], rows: [] },
  submissions: [],
};

vm.runInNewContext(code, {
  document: {
    activeElement: null,
    addEventListener(ev, fn) { if (ev === 'DOMContentLoaded') domLoaded = fn; },
    querySelector(sel) { return sel === '[data-course-admin]' ? root : null; },
    querySelectorAll() { return []; },
    getElementById() { return null; },
    createElement: mkNode,
    createTextNode(t) { return { textContent: String(t) }; },
    body: { contains() { return false; } },
  },
  window: { location: { href: 'http://localhost/c/demo/admin' }, history: { replaceState() {} } },
  fetch: async () => ({ ok: true, json: async () => payload }),
  URL,
  URLSearchParams,
  console,
});

(async () => {
  domLoaded();
  await new Promise((r) => setTimeout(r, 20));
  if (quizLink.hasAttribute('href')) {
    console.error('FAIL: quizLink should not have href when no quizzes remain');
    process.exit(1);
  }
  if (quizLink.getAttribute('aria-disabled') !== 'true') {
    console.error('FAIL: quizLink should be aria-disabled=true');
    process.exit(1);
  }
  const headText = gbHead.textContent;
  if (!headText.includes('s1') || headText.includes('archived-q1')) {
    console.error('FAIL: gbHead was not resynced: ' + headText);
    process.exit(1);
  }
  console.log('OK');
})();
"""
    proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"node failed: {proc.stderr or proc.stdout}"


def test_course_admin_toggle_session_auth_validation_and_atomic_update(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("A_TEACH", "a-teach")
    monkeypatch.setenv("A_DEMO", "a-demo")
    monkeypatch.setenv("A_STUD", "a-stud")
    monkeypatch.setenv("B_TEACH", "b-teach")

    course_a_dir = _write_rich_course(tmp_path, "ts-a", language="en")
    course_b_dir = _write_course(tmp_path, "ts-b", title="Beta")
    config = _build_config(
        tmp_path,
        [
            _local_entry(
                "ts-a",
                course_a_dir,
                mode="password",
                student_env="A_STUD",
                demo_env="A_DEMO",
                teacher_env="A_TEACH",
            ),
            _local_entry(
                "ts-b",
                course_b_dir,
                mode="public",
                teacher_env="B_TEACH",
            ),
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)

    with TestClient(app) as client:
        # Unauthenticated -> 401
        assert (
            client.post(
                "/api/c/ts-a/admin/toggle-session",
                json={"session_id": "s1", "is_visible": True},
            ).status_code
            == 401
        )

        # Student -> 403
        _login_course(client, "ts-a", "a-stud")
        assert (
            client.post(
                "/api/c/ts-a/admin/toggle-session",
                json={"session_id": "s1", "is_visible": True},
            ).status_code
            == 403
        )

        # Demo -> 403
        client.cookies.clear()
        _login_course(client, "ts-a", "a-demo")
        assert (
            client.post(
                "/api/c/ts-a/admin/toggle-session",
                json={"session_id": "s1", "is_visible": True},
            ).status_code
            == 403
        )

        # Cross-course teacher -> 403
        client.cookies.clear()
        _login_course(client, "ts-b", "b-teach")
        assert (
            client.post(
                "/api/c/ts-a/admin/toggle-session",
                json={"session_id": "s1", "is_visible": True},
            ).status_code
            == 403
        )

        # Course teacher -> 404 for unknown course or unknown session
        client.cookies.clear()
        _login_course(client, "ts-a", "a-teach")
        assert (
            client.post(
                "/api/c/missing/admin/toggle-session",
                json={"session_id": "s1", "is_visible": True},
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/c/ts-a/admin/toggle-session",
                json={"session_id": "does-not-exist", "is_visible": True},
            ).status_code
            == 404
        )

        # Teacher publishes entire s1 row atomically (all 5 configured content types)
        pub_resp = client.post(
            "/api/c/ts-a/admin/toggle-session",
            json={"session_id": "s1", "is_visible": True},
        )
        assert pub_resp.status_code == 200
        pub_data = pub_resp.json()
        assert pub_data["session_id"] == "s1"
        assert pub_data["is_visible"] is True
        assert pub_data["matrix"]["s1"] == {
            "lesson": True,
            "slides": True,
            "lab": True,
            "quiz": True,
            "solution": True,
        }
        assert pub_data["matrix"]["s2"] == {"lesson": False, "quiz": False}
        assert pub_data["summary"]["unlocked"] == 5
        assert pub_data["summary"]["total"] == 7

        # Teacher hides entire s1 row atomically
        hide_resp = client.post(
            "/api/c/ts-a/admin/toggle-session",
            json={"session_id": "s1", "is_visible": False},
        )
        assert hide_resp.status_code == 200
        hide_data = hide_resp.json()
        assert hide_data["is_visible"] is False
        assert hide_data["matrix"]["s1"] == {
            "lesson": False,
            "slides": False,
            "lab": False,
            "quiz": False,
            "solution": False,
        }
        assert hide_data["summary"]["unlocked"] == 0

        # Super-admin can also toggle a session row
        client.cookies.clear()
        _login_super_admin(client)
        sa_resp = client.post(
            "/api/c/ts-a/admin/toggle-session",
            json={"session_id": "s2", "is_visible": True},
        )
        assert sa_resp.status_code == 200
        assert sa_resp.json()["matrix"]["s2"] == {"lesson": True, "quiz": True}
        assert sa_resp.json()["summary"]["unlocked"] == 2


def test_course_admin_three_sections_deep_links_semantic_controls_and_sas_shell(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("S_TEACH", "s-teach")
    course_dir = _write_rich_course(tmp_path, "sas-course", language="en")
    config = _build_config(
        tmp_path,
        [_local_entry("sas-course", course_dir, mode="public", teacher_env="S_TEACH")],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)

    with TestClient(app) as client:
        app.state.polymd.quiz_repo.create_submission(
            course_slug="sas-course",
            student_name="Alice Martin",
            quiz_id="s1",
            score=2.0,
            total=2.0,
            percentage=100.0,
            answers_json={"selected": {"1": "A", "2": "B"}, "correct": {"1": True, "2": True}},
        )
        _login_course(client, "sas-course", "s-teach")

        # Default section = drip
        drip_resp = client.get("/c/sas-course/admin")
        assert drip_resp.status_code == 200
        html = drip_resp.text
        _assert_no_external_cdns(html)
        assert "/static/css/admin.css" in html
        assert "/static/js/ui-feedback.js" in html
        assert "/static/js/admin-course.js" in html
        assert "tailwind.min.css" not in html
        assert "polymd.css" not in html
        assert "alpine.min.js" not in html
        assert "mermaid.min.js" not in html
        assert "katex.min.js" not in html
        assert "studio-subbar" not in html
        assert "polymd-admin-shell" not in html

        # Three top-level section tabs + per-Session row toggles
        assert 'id="admin-section-tab-drip"' in html
        assert 'id="admin-section-tab-analytics"' in html
        assert 'id="admin-section-tab-sync"' in html
        assert 'id="admin-section-panel-drip"' in html
        assert 'id="admin-section-panel-analytics"' in html
        assert 'id="admin-section-panel-sync"' in html
        assert re.search(r'id="admin-section-tab-drip"[^>]*aria-selected="true"', html)
        assert re.search(r'id="admin-section-panel-analytics"[^>]*hidden', html)
        assert re.search(r'id="admin-section-panel-sync"[^>]*hidden', html)
        assert 'data-drip-row-toggle' in html
        assert 'data-toggle-session-url="/api/c/sas-course/admin/toggle-session"' in html

        # Semantic quiz picker button (NO non-semantic <tr role="button">)
        assert '<tr' in html
        assert not re.search(r'<tr[^>]*role="button"', html)
        assert re.search(r'<button[^>]*data-quiz-pick="s1"', html)

        # Unified export bar + sortable Gradebook column headers
        assert 'data-export-group' in html
        assert 'data-gb-sort-key="student"' in html
        assert 'aria-sort="ascending"' in html
        assert 'data-gb-sort-key="avg_attempted_pct"' in html

        # Deep-link ?section=analytics&tab=gradebook
        gb_resp = client.get("/c/sas-course/admin?section=analytics&tab=gradebook")
        assert gb_resp.status_code == 200
        gb_html = gb_resp.text
        assert re.search(r'id="admin-section-tab-analytics"[^>]*aria-selected="true"', gb_html)
        assert re.search(r'id="admin-section-panel-drip"[^>]*hidden', gb_html)
        assert re.search(r'id="admin-tab-gradebook"[^>]*aria-selected="true"', gb_html)
        assert re.search(r'id="admin-panel-quiz"[^>]*hidden', gb_html)
        assert not re.search(r'id="admin-panel-gradebook"[^>]*hidden', gb_html)

        # Deep-link ?section=sync
        sync_resp = client.get("/c/sas-course/admin?section=sync")
        assert sync_resp.status_code == 200
        sync_html = sync_resp.text
        assert re.search(r'id="admin-section-tab-sync"[^>]*aria-selected="true"', sync_html)
        assert re.search(r'id="admin-section-panel-drip"[^>]*hidden', sync_html)
        assert re.search(r'id="admin-section-panel-analytics"[^>]*hidden', sync_html)
        assert not re.search(r'id="admin-section-panel-sync"[^>]*hidden', sync_html)
        assert 'data-sync-trigger' in sync_html





