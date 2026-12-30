"""End-to-end HTTP tests for auth flows, course home, session views, and Base64 .md downloads."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from polymd.auth import ADMIN_COOKIE_NAME, course_cookie_name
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


def _build_config(
    tmp_path: Path,
    courses: list[CourseEntry],
    *,
    default_language: str = "en",
) -> PolymdConfig:
    return PolymdConfig(
        platform=PlatformConfig(
            title="PolyMD Portal",
            subtitle="Test Academy",
            default_language=default_language,  # type: ignore[arg-type]
            data_dir=str(tmp_path / "data"),
            sync_on_startup=False,
        ),
        courses=courses,
    )


def _dev_settings(
    tmp_path: Path,
    *,
    admin_key: str = "super-secret-admin",
    env: str = "development",
    cookie_secure: bool = False,
) -> RuntimeSettings:
    return RuntimeSettings(
        env=env,  # type: ignore[arg-type]
        cookie_secure=cookie_secure,
        auth_secret_key="dev-secret-key-with-at-least-thirty-two-bytes!",
        polymd_admin_key=admin_key,
        database_url=f"sqlite:///{(tmp_path / 'data' / 'test.db').resolve().as_posix()}",
    )


def test_platform_login_sets_admin_cookie_and_logout_clears_it(tmp_path: Path) -> None:
    config = _build_config(tmp_path, [])
    settings = _dev_settings(tmp_path, admin_key="admin-pass-123")

    with TestClient(create_app(config, settings)) as client:
        page = client.get("/login?next=/")
        assert page.status_code == 200
        assert '<main id="main-content"' in page.text
        assert 'type="password"' in page.text

        # Open redirect target is ignored safely.
        login_resp = client.post(
            "/login",
            data={"password": "admin-pass-123", "next": "https://evil.example/steal"},
            follow_redirects=False,
        )
        assert login_resp.status_code == 303
        assert login_resp.headers["location"] == "/admin"

        set_cookie = login_resp.headers["set-cookie"]
        assert f"{ADMIN_COOKIE_NAME}=" in set_cookie
        assert "HttpOnly" in set_cookie
        assert "Path=/" in set_cookie
        assert "samesite=lax" in set_cookie.lower()

        # Safe internal next target is respected.
        login_next = client.post(
            "/login",
            data={"password": "admin-pass-123", "next": "/"},
            follow_redirects=False,
        )
        assert login_next.status_code == 303
        assert login_next.headers["location"] == "/"

        # Logout clears cookie and redirects to catalog.
        logout_resp = client.get("/logout", follow_redirects=False)
        assert logout_resp.status_code == 303
        assert logout_resp.headers["location"] == "/"
        assert ADMIN_COOKIE_NAME not in client.cookies


def test_platform_login_enforces_lockout_and_rate_limiting(tmp_path: Path) -> None:
    clock = _ManualClock()
    config = _build_config(tmp_path, [])
    settings = _dev_settings(tmp_path, admin_key="right-key")

    app = create_app(config, settings, now_fn=clock)
    with TestClient(app) as client:
        # First 4 failures return 401; 5th failure triggers 429 lockout.
        for _ in range(4):
            resp = client.post(
                "/login",
                data={"password": "wrong-key"},
                headers={"X-Forwarded-For": "203.0.113.10"},
            )
            assert resp.status_code == 401

        locked = client.post(
            "/login",
            data={"password": "wrong-key"},
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert locked.status_code == 429
        assert int(locked.headers["retry-after"]) > 0

        # Even correct key is blocked during lockout window.
        blocked_good = client.post(
            "/login",
            data={"password": "right-key"},
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert blocked_good.status_code == 429

        # Different IP still works and is not locked out.
        other_ip = client.post(
            "/login",
            data={"password": "right-key"},
            headers={"X-Forwarded-For": "203.0.113.20"},
            follow_redirects=False,
        )
        assert other_ip.status_code == 303

        # After cooldown expires, original IP can log in again.
        clock.advance(901.0)
        recovered = client.post(
            "/login",
            data={"password": "right-key"},
            headers={"X-Forwarded-For": "203.0.113.10"},
            follow_redirects=False,
        )
        assert recovered.status_code == 303

        # Exhaust sliding-window login rate limit (10 req / 60s) on a fresh IP.
        for _ in range(10):
            r = client.post(
                "/login",
                data={"password": "right-key"},
                headers={"X-Forwarded-For": "198.51.100.9"},
                follow_redirects=False,
            )
            assert r.status_code == 303
        rate_limited = client.post(
            "/login",
            data={"password": "right-key"},
            headers={"X-Forwarded-For": "198.51.100.9"},
            follow_redirects=False,
        )
        assert rate_limited.status_code == 429
        assert int(rate_limited.headers["retry-after"]) > 0


def _write_course_dir(
    root: Path,
    slug: str,
    *,
    title: str,
    language: str = "en",
    accent: str = "#0f766e",
    first_session_open: bool = True,
    unlock_all: bool = False,
    with_resources: bool = False,
    with_assessments: bool = False,
    with_image: bool = False,
) -> Path:
    course_dir = root / slug
    (course_dir / "s1").mkdir(parents=True, exist_ok=True)
    (course_dir / "s2").mkdir(parents=True, exist_ok=True)

    image_md = ""
    if with_image:
        img_dir = course_dir / "s1" / "images"
        img_dir.mkdir(parents=True, exist_ok=True)
        (img_dir / "diagram.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
            '<rect width="10" height="10" fill="#0f766e"/></svg>',
            encoding="utf-8",
        )
        image_md = "\n![Diagram](images/diagram.svg)\n"

    (course_dir / "s1" / "lesson.md").write_text(
        "---\n"
        "title: First Lesson Title\n"
        "duration: 45 min\n"
        "summary: Getting started summary.\n"
        "---\n\n"
        "## Overview\n\n"
        "Welcome to **session one** lesson body.\n"
        f"{image_md}\n"
        "### Details\n\n"
        "Deep dive paragraph content.\n",
        encoding="utf-8",
    )
    (course_dir / "s1" / "solution.md").write_text(
        "---\n"
        "title: First Solution Title\n"
        "---\n\n"
        "## Solution Steps\n\n"
        "Secret solution marker XYZ-999.\n"
        f"{image_md}",
        encoding="utf-8",
    )
    (course_dir / "s2" / "lesson.md").write_text(
        "---\n"
        "title: Second Lesson Title\n"
        "---\n\n"
        "## Next Topic\n\n"
        "Session two locked lesson marker SEC-222.\n",
        encoding="utf-8",
    )

    extra_yaml: list[str] = []
    if with_resources:
        (course_dir / "ref.md").write_text("# Ref\n\nReference page.", encoding="utf-8")
        extra_yaml.extend(
            [
                "resources:",
                "  pages:",
                "    - id: ref",
                '      title: "Reference"',
                '      file: "ref.md"',
            ]
        )
    if with_assessments:
        (course_dir / "rubric.md").write_text("# Rubric\n\nGrading rubric.", encoding="utf-8")
        extra_yaml.extend(
            [
                "assessments:",
                '  rubric: "rubric.md"',
            ]
        )

    manifest_lines = [
        'schema_version: "1"',
        f'title: "{title}"',
        f'code: "{slug.upper()}"',
        f'subtitle: "Subtitle {title}"',
        f'description: "Overview for {title}"',
        f'language: "{language}"',
        "theme:",
        f'  accent: "{accent}"',
        "defaults:",
        f"  first_session_open: {'true' if first_session_open else 'false'}",
        f"  unlock_all: {'true' if unlock_all else 'false'}",
        "sessions:",
        "  - id: s1",
        '    title: "Foundations"',
        '    duration: "90 min"',
        '    lesson: "s1/lesson.md"',
        '    solution: "s1/solution.md"',
        "  - id: s2",
        '    title: "Advanced"',
        '    lesson: "s2/lesson.md"',
        *extra_yaml,
    ]
    (course_dir / "course.yaml").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    return course_dir


def test_course_access_modes_isolation_and_public_elevation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CA_STUDENT", "ca-stu")
    monkeypatch.setenv("CA_DEMO", "ca-demo")
    monkeypatch.setenv("CA_TEACHER", "ca-teach")
    monkeypatch.setenv("CB_STUDENT", "cb-stu")
    monkeypatch.setenv("PUB_TEACHER", "pub-teach")

    dir_a = _write_course_dir(tmp_path, "course-a", title="Course A", language="en")
    dir_b = _write_course_dir(tmp_path, "course-b", title="Course B", language="fr")
    dir_pub = _write_course_dir(tmp_path, "course-pub", title="Public Course", language="fr")

    courses = [
        CourseEntry(
            slug="course-a",
            source=LocalCourseSource(path=str(dir_a), resolved_path=dir_a),
            listed=False,
            access=CourseAccessConfig(
                mode="password",
                student_password_env="CA_STUDENT",
                demo_password_env="CA_DEMO",
                teacher_password_env="CA_TEACHER",
            ),
        ),
        CourseEntry(
            slug="course-b",
            source=LocalCourseSource(path=str(dir_b), resolved_path=dir_b),
            listed=True,
            access=CourseAccessConfig(
                mode="password",
                student_password_env="CB_STUDENT",
            ),
        ),
        CourseEntry(
            slug="course-pub",
            source=LocalCourseSource(path=str(dir_pub), resolved_path=dir_pub),
            listed=True,
            access=CourseAccessConfig(
                mode="public",
                teacher_password_env="PUB_TEACHER",
            ),
        ),
    ]
    config = _build_config(tmp_path, courses)
    with TestClient(create_app(config, _dev_settings(tmp_path))) as client:
        # Unknown course returns 404.
        assert client.get("/c/nonexistent").status_code == 404
        assert client.get("/c/nonexistent/login").status_code == 404

        # Unlisted password-mode course redirects to its login when unauthenticated.
        unauth_a = client.get("/c/course-a", follow_redirects=False)
        assert unauth_a.status_code == 303
        assert unauth_a.headers["location"].startswith("/c/course-a/login")

        # Public course opens directly without login.
        pub_resp = client.get("/c/course-pub")
        assert pub_resp.status_code == 200
        assert '<html lang="fr"' in pub_resp.text
        assert "Public Course" in pub_resp.text

        # Sign in as teacher on Course A (cookie must have Path=/).
        login_a = client.post(
            "/c/course-a/login",
            data={"password": "ca-teach"},
            follow_redirects=False,
        )
        assert login_a.status_code == 303
        assert login_a.headers["location"] == "/c/course-a"
        assert "Path=/" in login_a.headers["set-cookie"]
        assert f"{course_cookie_name('course-a')}=" in login_a.headers["set-cookie"]

        # Unlisted Course A is now reachable with teacher banner.
        home_a = client.get("/c/course-a")
        assert home_a.status_code == 200
        assert "Course A" in home_a.text
        assert "Teacher mode" in home_a.text

        # Course A teacher credential grants ZERO access on password-mode Course B.
        home_b = client.get("/c/course-b", follow_redirects=False)
        assert home_b.status_code == 303
        assert home_b.headers["location"].startswith("/c/course-b/login")

        # Public course login stays accessible for teacher role elevation.
        pub_login_page = client.get("/c/course-pub/login")
        assert pub_login_page.status_code == 200
        pub_elev = client.post(
            "/c/course-pub/login",
            data={"password": "pub-teach"},
            follow_redirects=False,
        )
        assert pub_elev.status_code == 303
        pub_teacher_home = client.get("/c/course-pub")
        assert pub_teacher_home.status_code == 200
        assert "Mode enseignant" in pub_teacher_home.text

        # Per-course logout clears only that course cookie.
        out_a = client.get("/logout?course=course-a", follow_redirects=False)
        assert out_a.status_code == 303
        assert out_a.headers["location"] == "/c/course-a"
        assert client.get("/c/course-a", follow_redirects=False).status_code == 303
        assert course_cookie_name("course-pub") in client.cookies


def test_course_home_lazy_drip_init_accent_i18n_and_optional_nav(tmp_path: Path) -> None:
    dir_fr = _write_course_dir(
        tmp_path,
        "algo-fr",
        title="Algorithmique",
        language="fr",
        accent="#be123c",
        first_session_open=True,
        unlock_all=False,
        with_resources=False,
        with_assessments=False,
    )
    course = CourseEntry(
        slug="algo-fr",
        source=LocalCourseSource(path=str(dir_fr), resolved_path=dir_fr),
        listed=True,
    )
    config = _build_config(tmp_path, [course], default_language="en")
    app = create_app(config, _dev_settings(tmp_path))

    with TestClient(app) as client:
        # No drip rows exist before first visit.
        assert app.state.polymd.drip_repo.get_matrix("algo-fr") == {}

        resp = client.get("/c/algo-fr")
        assert resp.status_code == 200
        html = resp.text

        # Course language overrides platform default ("fr" over "en").
        assert '<html lang="fr"' in html
        assert "Séance 1" in html
        assert "Séance 2" in html
        assert "--polymd-accent: #be123c;" in html

        # Drip progress: 3 configured items (s1 lesson, s1 solution, s2 lesson), 1 unlocked.
        assert 'role="progressbar"' in html
        assert "1 / 3" in html
        assert "Disponible" in html
        assert "Verrouillé" in html

        # Optional nav links stay hidden when unconfigured.
        assert "/c/algo-fr/resources" not in html
        assert "/c/algo-fr/assessments" not in html

        # Lazy init wrote rows once; modifying a row is NOT overwritten on next GET.
        app.state.polymd.drip_repo.set_visibility("algo-fr", "s2", "lesson", True)
        resp2 = client.get("/c/algo-fr")
        assert resp2.status_code == 200
        assert "2 / 3" in resp2.text


def test_session_view_aria_tabs_drip_gating_and_toc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEMO_PASS", "demo-secret")
    monkeypatch.setenv("TEACH_PASS", "teach-secret")
    monkeypatch.setenv("STU_PASS", "stu-secret")

    course_dir = _write_course_dir(
        tmp_path,
        "python-101",
        title="Python 101",
        language="en",
        first_session_open=True,
        unlock_all=False,
    )
    course = CourseEntry(
        slug="python-101",
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
        listed=True,
        access=CourseAccessConfig(
            mode="password",
            student_password_env="STU_PASS",
            demo_password_env="DEMO_PASS",
            teacher_password_env="TEACH_PASS",
        ),
    )
    config = _build_config(tmp_path, [course])

    with TestClient(create_app(config, _dev_settings(tmp_path))) as client:
        # Unauthenticated visit to password-mode session redirects to login.
        unauth = client.get("/c/python-101/session/s1", follow_redirects=False)
        assert unauth.status_code == 303
        assert unauth.headers["location"].startswith("/c/python-101/login")

        # Sign in as student.
        assert (
            client.post(
                "/c/python-101/login",
                data={"password": "stu-secret"},
                follow_redirects=False,
            ).status_code
            == 303
        )

        # Unknown session returns 404.
        assert client.get("/c/python-101/session/unknown").status_code == 404

        # Session 1 lesson is unlocked; unconfigured types (slides, lab, quiz) are hidden.
        s1_resp = client.get("/c/python-101/session/s1")
        assert s1_resp.status_code == 200
        html = s1_resp.text
        assert 'role="tablist"' in html
        assert 'role="tab"' in html
        assert 'aria-selected="true"' in html
        assert 'role="tabpanel"' in html
        assert 'id="tab-lesson"' in html
        assert 'id="tab-solution"' in html
        assert 'id="tab-slides"' not in html
        assert 'id="tab-lab"' not in html
        assert 'id="tab-quiz"' not in html

        # Rendered lesson HTML, sticky TOC entries, reading progress, and download link.
        assert "Welcome to <strong>session one</strong> lesson body." in html
        assert 'href="#overview"' in html
        assert 'href="#details"' in html
        assert "polymd-reading-progress" in html
        assert "/c/python-101/download/session/s1/lesson" in html

        # Solution tab is locked for student — secret marker must NOT appear.
        s1_sol = client.get("/c/python-101/session/s1?tab=solution")
        assert s1_sol.status_code == 200
        assert "Secret solution marker XYZ-999" not in s1_sol.text
        assert "This content is currently locked" in s1_sol.text

        # Session 2 lesson is locked for student — secret marker must NOT appear.
        s2_stu = client.get("/c/python-101/session/s2")
        assert s2_stu.status_code == 200
        assert "SEC-222" not in s2_stu.text
        assert "This content is currently locked" in s2_stu.text

        # Demo role bypasses Drip Content locks for both solution and s2 lesson.
        assert (
            client.post(
                "/c/python-101/login",
                data={"password": "demo-secret"},
                follow_redirects=False,
            ).status_code
            == 303
        )
        s1_sol_demo = client.get("/c/python-101/session/s1?tab=solution")
        assert s1_sol_demo.status_code == 200
        assert "Secret solution marker XYZ-999" in s1_sol_demo.text
        assert "Demo mode" in s1_sol_demo.text

        s2_demo = client.get("/c/python-101/session/s2")
        assert s2_demo.status_code == 200
        assert "SEC-222" in s2_demo.text

        # Super-admin also bypasses Drip Content locks.
        client.get("/logout?course=python-101", follow_redirects=False)
        client.post("/login", data={"password": "super-secret-admin"}, follow_redirects=False)
        s1_sol_admin = client.get("/c/python-101/session/s1?tab=solution")
        assert s1_sol_admin.status_code == 200
        assert "Secret solution marker XYZ-999" in s1_sol_admin.text


def test_french_course_errors_markdown_labels_and_session_aria_landmarks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FR_STU_PW", "fr-stu")
    course_dir = tmp_path / "courses" / "cours-fr"
    (course_dir / "lessons").mkdir(parents=True)
    (course_dir / "solutions").mkdir(parents=True)
    (course_dir / "slides").mkdir(parents=True)
    (course_dir / "lessons" / "s1.md").write_text(
        "## Intro\n\n> [!WARNING]\n> Attention au piège.\n\n```python\nx = 1\n```\n",
        encoding="utf-8",
    )
    (course_dir / "solutions" / "s1.md").write_text("## Corrigé\n\nSecret.\n", encoding="utf-8")
    (course_dir / "slides" / "s2.html").write_text("<html><head></head><body>s2</body></html>", encoding="utf-8")
    (course_dir / "course.yaml").write_text(
        """\
schema_version: "1"
title: "Cours FR"
language: "fr"
defaults:
  first_session_open: true
  unlock_all: false
sessions:
  - id: s1
    title: "Séance 1"
    lesson: lessons/s1.md
    solution: solutions/s1.md
  - id: s2
    title: "Séance 2"
    slides:
      html: slides/s2.html
""",
        encoding="utf-8",
    )

    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="cours-fr",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir.resolve()),
                listed=True,
                access=CourseAccessConfig(mode="password", student_password_env="FR_STU_PW"),
            )
        ],
    )
    with TestClient(create_app(config, _dev_settings(tmp_path))) as client:
        assert (
            client.post(
                "/c/cours-fr/login",
                data={"password": "fr-stu"},
                follow_redirects=False,
            ).status_code
            == 303
        )

        # Locked 403 error responses on a French course must be localized in French.
        locked_slides_raw = client.get("/c/cours-fr/slides/s2/raw")
        assert locked_slides_raw.status_code == 403
        assert "verrouillé" in locked_slides_raw.text.lower()
        assert "currently locked" not in locked_slides_raw.text.lower()

        # Teacher-only Slide Presenter 403 response is also localized in French for students.
        presenter_denied = client.get("/c/cours-fr/slides/s2")
        assert presenter_denied.status_code == 403
        assert "enseignants" in presenter_denied.text.lower()
        assert "restricted to teachers" not in presenter_denied.text.lower()

        locked_dl = client.get("/c/cours-fr/download/session/s1/solution")
        assert locked_dl.status_code == 403
        assert "verrouillé" in locked_dl.text.lower()
        assert "currently locked" not in locked_dl.text.lower()

        # Rendered Markdown uses localized French alert/copy labels.
        s1_html = client.get("/c/cours-fr/session/s1").text
        assert "Avertissement" in s1_html
        assert 'data-copied-label="Copié"' in s1_html
        assert ">Copier</button>" in s1_html

        # No duplicate ARIA landmark labels on session.html.
        assert s1_html.count('aria-label="Navigation principale"') == 1
        assert s1_html.count('aria-label="Sommaire"') == 1


def test_controlled_base64_markdown_downloads_and_traversal_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STU_DL", "stu-dl")
    monkeypatch.setenv("DEMO_DL", "demo-dl")

    course_dir = _write_course_dir(
        tmp_path,
        "dl-course",
        title="Downloads Course",
        first_session_open=True,
        unlock_all=False,
        with_image=True,
    )
    svg_bytes = (course_dir / "s1" / "images" / "diagram.svg").read_bytes()
    expected_b64 = base64.b64encode(svg_bytes).decode("ascii")

    # Also drop a secret file outside the course root to verify traversal rejection.
    outside_secret = tmp_path / "host-secret.txt"
    outside_secret.write_text("TOP-SECRET-HOST-FILE", encoding="utf-8")

    course = CourseEntry(
        slug="dl-course",
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
        listed=True,
        access=CourseAccessConfig(
            mode="password",
            student_password_env="STU_DL",
            demo_password_env="DEMO_DL",
        ),
    )
    config = _build_config(tmp_path, [course])

    with TestClient(create_app(config, _dev_settings(tmp_path))) as client:
        # Unauthenticated download on password-mode course redirects to login.
        unauth_dl = client.get("/c/dl-course/download/session/s1/lesson", follow_redirects=False)
        assert unauth_dl.status_code == 303
        assert unauth_dl.headers["location"].startswith("/c/dl-course/login")

        # Student can download unlocked lesson with Base64-embedded SVG image.
        client.post("/c/dl-course/login", data={"password": "stu-dl"}, follow_redirects=False)
        lesson_dl = client.get("/c/dl-course/download/session/s1/lesson")
        assert lesson_dl.status_code == 200
        assert lesson_dl.headers["content-type"].startswith("text/markdown")
        assert "attachment;" in lesson_dl.headers["content-disposition"]
        assert f"data:image/svg+xml;base64,{expected_b64}" in lesson_dl.text

        # Student is blocked (403) from downloading locked solution directly.
        sol_blocked = client.get("/c/dl-course/download/session/s1/solution")
        assert sol_blocked.status_code == 403
        assert "XYZ-999" not in sol_blocked.text

        # Demo user CAN download locked solution with Base64-embedded image.
        client.post("/c/dl-course/login", data={"password": "demo-dl"}, follow_redirects=False)
        sol_demo = client.get("/c/dl-course/download/session/s1/solution")
        assert sol_demo.status_code == 200
        assert "XYZ-999" in sol_demo.text
        assert f"data:image/svg+xml;base64,{expected_b64}" in sol_demo.text

        # Path traversal attempts never leak host files and never 500.
        for bad_url in (
            "/c/dl-course/download/%2e%2e/host-secret.txt",
            "/c/dl-course/download/session/s1/%2e%2e/%2e%2e/host-secret.txt",
            "/c/dl-course/download/..%2fhost-secret.txt",
        ):
            bad_resp = client.get(bad_url)
            assert bad_resp.status_code in {400, 403, 404}
            assert "TOP-SECRET-HOST-FILE" not in bad_resp.text


def test_download_rejects_image_escaping_course_root(tmp_path: Path) -> None:
    course_dir = _write_course_dir(tmp_path, "escape-course", title="Escape Course")
    secret_img = tmp_path / "secret.png"
    secret_img.write_bytes(b"\x89PNG\r\n\x1a\nsecret")
    (course_dir / "s1" / "lesson.md").write_text(
        "---\ntitle: Escape\n---\n\n![Leak](../../secret.png)\n",
        encoding="utf-8",
    )
    course = CourseEntry(
        slug="escape-course",
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
        listed=True,
    )
    config = _build_config(tmp_path, [course])

    with TestClient(create_app(config, _dev_settings(tmp_path))) as client:
        resp = client.get("/c/escape-course/download/session/s1/lesson")
        assert resp.status_code == 403


