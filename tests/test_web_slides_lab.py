"""End-to-end HTTP tests for Marp slide viewer, lab tab, and controlled downloads."""

from __future__ import annotations

import io
import os
import zipfile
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


def _build_config(tmp_path: Path, courses: list[CourseEntry]) -> PolymdConfig:
    return PolymdConfig(
        platform=PlatformConfig(
            title="PolyMD Portal",
            subtitle="Slides & Lab Tests",
            default_language="en",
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
        polymd_admin_key="admin-secret-key",
        database_url=f"sqlite:///{(tmp_path / 'data' / 'test.db').resolve().as_posix()}",
    )


def _create_slides_course(
    tmp_path: Path,
    *,
    slug: str = "slides-course",
    language: str = "en",
    mode: str = "public",
    unlock_all: bool = False,
    include_html: bool = True,
    include_pdf: bool = True,
) -> tuple[Path, CourseEntry]:
    course_dir = tmp_path / "courses" / slug
    slides_dir = course_dir / "sessions" / "s1" / "slides"
    assets_dir = slides_dir / "assets"
    assets_dir.mkdir(parents=True)

    (slides_dir / "deck.md").write_text(
        "---\nmarp: true\ntheme: default\nsize: 16:9\n---\n\n# Hello Slides\n",
        encoding="utf-8",
    )
    if include_html:
        (slides_dir / "deck.html").write_text(
            "<!DOCTYPE html><html><head><title>Deck</title></head>"
            "<body><section><h1>Precompiled Marp Slide 1</h1></section></body></html>",
            encoding="utf-8",
        )
    if include_pdf:
        (slides_dir / "deck.pdf").write_bytes(b"%PDF-1.4\n% Fake PDF for tests\n%%EOF\n")

    (assets_dir / "diagram.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>',
        encoding="utf-8",
    )

    slides_yaml = ["      source: sessions/s1/slides/deck.md"]
    if include_html:
        slides_yaml.append("      html: sessions/s1/slides/deck.html")
    if include_pdf:
        slides_yaml.append("      pdf: sessions/s1/slides/deck.pdf")

    (course_dir / "course.yaml").write_text(
        "\n".join(
            [
                'schema_version: "1"',
                f'title: "Course {slug}"',
                f'language: "{language}"',
                "defaults:",
                "  first_session_open: true",
                f"  unlock_all: {'true' if unlock_all else 'false'}",
                "sessions:",
                "  - id: s1",
                '    title: "Intro Session"',
                "    slides:",
                *slides_yaml,
                "  - id: s2",
                '    title: "Locked Session"',
                "    slides:",
                "      source: sessions/s1/slides/deck.md",
                "      html: sessions/s1/slides/deck.html",
                "      pdf: sessions/s1/slides/deck.pdf",
                "",
            ]
        ),
        encoding="utf-8",
    )

    access = CourseAccessConfig(
        mode=mode,  # type: ignore[arg-type]
        student_password_env="TEST_SLIDES_STUDENT_PW" if mode == "password" else None,
        demo_password_env="TEST_SLIDES_DEMO_PW",
        teacher_password_env="TEST_SLIDES_TEACHER_PW",
    )
    entry = CourseEntry(
        slug=slug,
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir.resolve()),
        listed=True,
        access=access,
    )
    return course_dir, entry


def _login_teacher(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    slug: str = "slides-course",
    password: str = "teacher-pw",
) -> None:
    monkeypatch.setenv("TEST_SLIDES_TEACHER_PW", password)
    resp = client.post(
        f"/c/{slug}/login",
        data={"password": password},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_slides_viewer_serves_precompiled_html_and_pdf_link(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _course_dir, entry = _create_slides_course(tmp_path)
    config = _build_config(tmp_path, [entry])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        # Anonymous visitors on public courses get clean inline preview without Slide Presenter.
        assert client.get("/c/slides-course/slides/s1").status_code == 403
        home = client.get("/c/slides-course")
        assert home.status_code == 200
        assert 'href="/c/slides-course/slides/s1"' not in home.text

        tab = client.get("/c/slides-course/session/s1?tab=slides")
        assert tab.status_code == 200
        assert 'src="/c/slides-course/slides/s1/raw?embed=preview"' in tab.text
        assert 'href="/c/slides-course/slides/s1"' not in tab.text
        assert "allowfullscreen" not in tab.text.lower()
        assert "sas-slides-frame-wrap" in tab.text
        assert "polymd-slides-preview-16x9" not in tab.text
        assert 'href="/c/slides-course/download/session/s1/slides.pdf"' in tab.text

        # Raw bare route preserves precompiled HTML cleanly; embed modes inject targeted CSS.
        raw = client.get("/c/slides-course/slides/s1/raw")
        assert raw.status_code == 200
        assert "text/html" in raw.headers["content-type"]
        assert "Precompiled Marp Slide 1" in raw.text
        assert raw.headers["x-frame-options"] == "SAMEORIGIN"
        assert "data-polymd-slide-embed" not in raw.text

        raw_preview = client.get("/c/slides-course/slides/s1/raw?embed=preview")
        assert raw_preview.status_code == 200
        assert 'data-polymd-slide-embed="preview"' in raw_preview.text
        assert 'data-bespoke-marp-osc="fullscreen"' in raw_preview.text
        assert 'data-bespoke-marp-osc="presenter"' in raw_preview.text

        raw_presenter = client.get("/c/slides-course/slides/s1/raw?embed=presenter")
        assert raw_presenter.status_code == 200
        assert 'data-polymd-slide-embed="presenter"' in raw_presenter.text
        assert ".bespoke-marp-osc" in raw_presenter.text

        pdf = client.get("/c/slides-course/download/session/s1/slides.pdf")
        assert pdf.status_code == 200
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.content.startswith(b"%PDF-1.4")
        assert "attachment;" in pdf.headers["content-disposition"]

        # Teacher receives standalone full-viewport Slide Presenter stage without site chrome.
        _login_teacher(client, monkeypatch)
        home_teacher = client.get("/c/slides-course")
        assert home_teacher.status_code == 200
        assert 'href="/c/slides-course/slides/s1"' in home_teacher.text

        tab_teacher = client.get("/c/slides-course/session/s1?tab=slides")
        assert tab_teacher.status_code == 200
        assert 'href="/c/slides-course/slides/s1"' in tab_teacher.text
        assert "allowfullscreen" in tab_teacher.text.lower()

        viewer = client.get("/c/slides-course/slides/s1")
        assert viewer.status_code == 200
        assert viewer.headers["x-frame-options"] == "SAMEORIGIN"
        assert '<main id="main-content"' in viewer.text
        assert 'src="/c/slides-course/slides/s1/raw?embed=presenter"' in viewer.text
        assert 'href="/c/slides-course/download/session/s1/slides.pdf"' in viewer.text
        assert "data-slide-presenter" in viewer.text
        assert "data-presenter-tools" in viewer.text
        assert "data-presenter-canvas" in viewer.text
        assert "studio-top" not in viewer.text
        assert "studio-subbar" not in viewer.text
        assert "polymd-breadcrumb-bar" not in viewer.text
        assert "<footer" not in viewer.text.lower()
        assert "cdn.tailwindcss.com" not in viewer.text
        assert "cdn.jsdelivr.net" not in viewer.text
        assert "/static/js/slide-presenter-state.js" in viewer.text
        assert "/static/js/slide-presenter-bridge.js" in viewer.text
        assert "/static/js/slide-presenter.js" in viewer.text
        assert "<h1" in viewer.text


def test_slide_presenter_mounts_classroom_tools_localized_offline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import re

    _en_dir, entry_en = _create_slides_course(tmp_path, slug="tools-en", language="en")
    _fr_dir, entry_fr = _create_slides_course(tmp_path, slug="tools-fr", language="fr")
    config = _build_config(tmp_path, [entry_en, entry_fr])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        _login_teacher(client, monkeypatch, slug="tools-en")
        en_resp = client.get("/c/tools-en/slides/s1")
        assert en_resp.status_code == 200
        en_html = en_resp.text

        # Annotation & laser canvases, palette controls, curtains, timer, shortcuts modal
        for marker in (
            "data-presenter-annotation-canvas",
            "data-presenter-laser-canvas",
            "data-presenter-palette",
            'data-presenter-tool="cursor"',
            'data-presenter-tool="pen"',
            'data-presenter-tool="highlighter"',
            'data-presenter-tool="arrow"',
            'data-presenter-tool="eraser"',
            'data-presenter-tool="laser"',
            "data-presenter-undo",
            "data-presenter-redo",
            "data-presenter-clear-slide",
            "data-presenter-clear-all",
            "data-presenter-curtain",
            "data-presenter-blackout",
            "data-presenter-whiteout",
            "data-presenter-timer-display",
            "data-presenter-timer-toggle",
            "data-presenter-timer-reset",
            "data-presenter-shortcuts",
            "data-presenter-shortcuts-toggle",
            'aria-modal="true"',
            'role="dialog"',
        ):
            assert marker in en_html, f"Missing marker: {marker}"

        # EN strings
        assert "Classroom tools" in en_html
        assert "Laser pointer" in en_html
        assert "Blackout screen" in en_html
        assert "Whiteout screen" in en_html
        assert "Elapsed classroom timer" in en_html
        assert "Slide Presenter keyboard shortcuts" in en_html

        # Zero inline <script> blocks and zero external CDN references
        for match in re.finditer(r"<script\b([^>]*)>(.*?)</script>", en_html, re.IGNORECASE | re.DOTALL):
            attrs, body = match.group(1), match.group(2).strip()
            assert "src=" in attrs.lower(), f"Inline script found: {body[:60]}"
            assert "http://" not in attrs.lower() and "https://" not in attrs.lower()
        assert "cdn.tailwindcss.com" not in en_html
        assert "cdn.jsdelivr.net" not in en_html
        assert "unpkg.com" not in en_html
        assert "fonts.googleapis.com" not in en_html

        # FR localization parity
        _login_teacher(client, monkeypatch, slug="tools-fr")
        fr_resp = client.get("/c/tools-fr/slides/s1")
        assert fr_resp.status_code == 200
        fr_html = fr_resp.text
        assert "Outils de classe" in fr_html
        assert "Pointeur laser" in fr_html
        assert "Écran noir" in fr_html
        assert "Écran blanc" in fr_html
        assert "Chronomètre de cours" in fr_html
        assert "Raccourcis clavier du présentateur" in fr_html
        assert "<kbd>Espace</kbd>" in fr_html
        assert "<kbd>Début</kbd>" in fr_html
        assert "<kbd>Fin</kbd>" in fr_html
        assert "<kbd>Échap</kbd>" in fr_html
        assert "<kbd>Page suiv.</kbd>" in fr_html
        assert "<kbd>Page préc.</kbd>" in fr_html
        assert "<kbd>Ctrl+Y</kbd>" in fr_html


def test_dual_screen_presenter_window_contract_localization_and_launch_button(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import re

    _en_dir, entry_en = _create_slides_course(tmp_path, slug="pw-en", language="en")
    _fr_dir, entry_fr = _create_slides_course(tmp_path, slug="pw-fr", language="fr")
    config = _build_config(tmp_path, [entry_en, entry_fr])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        # Anonymous visitor on public course receives 403.
        assert client.get("/c/pw-en/slides/s1/presenter").status_code == 403

        # Teacher sees Presenter View launch link + P shortcut on main Slide Presenter stage.
        _login_teacher(client, monkeypatch, slug="pw-en")
        stage = client.get("/c/pw-en/slides/s1")
        assert stage.status_code == 200
        assert 'href="/c/pw-en/slides/s1/presenter"' in stage.text
        assert "data-presenter-open-window" in stage.text
        assert "<kbd>P</kbd>" in stage.text
        assert "Open dual-screen presenter window" in stage.text

        # Standalone Dual-screen Presenter Window contract (EN).
        en_resp = client.get("/c/pw-en/slides/s1/presenter")
        assert en_resp.status_code == 200
        assert en_resp.headers["x-frame-options"] == "SAMEORIGIN"
        en_html = en_resp.text

        for marker in (
            "data-presenter-window",
            "data-pw-current-iframe",
            "data-pw-next-iframe",
            "data-pw-end-overlay",
            "data-pw-notes",
            "data-pw-notes-dec",
            "data-pw-notes-inc",
            "data-pw-notes-empty",
            "data-pw-timer-display",
            "data-pw-timer-toggle",
            "data-pw-timer-reset",
            "data-pw-clock",
            "data-pw-prev",
            "data-pw-next",
            "data-pw-blackout",
            "data-pw-whiteout",
            'src="/c/pw-en/slides/s1/raw?embed=presenter"',
            "/static/js/slide-presenter-state.js",
            "/static/js/slide-presenter-bridge.js",
            "/static/js/slide-presenter-window.js",
            "/static/css/slide-presenter.css",
            'role="region"',
            'role="status"',
        ):
            assert marker in en_html, f"Missing marker: {marker}"

        # No duplicated annotation canvas, no site chrome, no inline scripts, no layout inline styles, no CDNs.
        assert "data-presenter-annotation-canvas" not in en_html
        assert "studio-top" not in en_html
        assert "studio-subbar" not in en_html
        assert "polymd-breadcrumb-bar" not in en_html
        assert "<footer" not in en_html.lower()
        body_styles = re.findall(r'<body\b[^>]*\sstyle="([^"]*)"', en_html, re.IGNORECASE)
        assert len(body_styles) == 1
        assert "--accent-dark:" in body_styles[0]
        assert "--accent-dark-ink:" in body_styles[0]
        all_styles = re.findall(r'\sstyle="([^"]*)"', en_html, re.IGNORECASE)
        assert all_styles == body_styles, f"Unexpected inline styles outside <body>: {all_styles}"
        for match in re.finditer(r"<script\b([^>]*)>(.*?)</script>", en_html, re.IGNORECASE | re.DOTALL):
            attrs, body = match.group(1), match.group(2).strip()
            assert "src=" in attrs.lower(), f"Inline script found: {body[:60]}"
            assert "http://" not in attrs.lower() and "https://" not in attrs.lower()
        for cdn in (
            "cdn.tailwindcss.com",
            "cdn.jsdelivr.net",
            "unpkg.com",
            "fonts.googleapis.com",
            "fonts.gstatic.com",
            "cdnjs.cloudflare.com",
        ):
            assert cdn not in en_html

        # EN strings.
        assert "Current slide" in en_html
        assert "Next slide" in en_html
        assert "End of presentation" in en_html
        assert "Speaker notes" in en_html
        assert "No speaker notes for this slide." in en_html
        assert "Current time" in en_html

        # FR localization parity.
        _login_teacher(client, monkeypatch, slug="pw-fr")
        fr_resp = client.get("/c/pw-fr/slides/s1/presenter")
        assert fr_resp.status_code == 200
        fr_html = fr_resp.text
        assert "Diapositive actuelle" in fr_html
        assert "Diapositive suivante" in fr_html
        assert "Fin de la présentation" in fr_html
        assert "Notes de l&#39;orateur" in fr_html or "Notes de l'orateur" in fr_html
        assert "Aucune note pour cette diapositive." in fr_html
        assert "Heure actuelle" in fr_html


def test_dual_screen_presenter_enforces_access_mode_roles_and_uncompiled_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_SLIDES_STUDENT_PW", "student-pw")
    monkeypatch.setenv("TEST_SLIDES_DEMO_PW", "demo-pw")
    monkeypatch.setenv("TEST_SLIDES_TEACHER_PW", "teacher-pw")
    _locked_dir, entry_locked = _create_slides_course(tmp_path, slug="pw-locked", mode="password")
    _en_raw_dir, entry_en_raw = _create_slides_course(
        tmp_path, slug="pw-en-raw", language="en", include_html=False, include_pdf=False
    )
    _fr_raw_dir, entry_fr_raw = _create_slides_course(
        tmp_path, slug="pw-fr-raw", language="fr", include_html=False, include_pdf=False
    )
    config = _build_config(tmp_path, [entry_locked, entry_en_raw, entry_fr_raw])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        # Unauthenticated password course redirects 303 to login.
        unauth = client.get("/c/pw-locked/slides/s1/presenter", follow_redirects=False)
        assert unauth.status_code == 303
        assert unauth.headers["location"].startswith("/c/pw-locked/login")

        # Student -> 403.
        assert client.post("/c/pw-locked/login", data={"password": "student-pw"}, follow_redirects=False).status_code == 303
        assert client.get("/c/pw-locked/slides/s1/presenter").status_code == 403
        assert client.get("/c/pw-locked/slides/s2/presenter").status_code == 403

        # Demo -> 403.
        assert client.post("/c/pw-locked/login", data={"password": "demo-pw"}, follow_redirects=False).status_code == 303
        assert client.get("/c/pw-locked/slides/s1/presenter").status_code == 403
        assert client.get("/c/pw-locked/slides/s2/presenter").status_code == 403

        # Teacher -> 200 on both unlocked and drip-locked decks (with badge on s2).
        assert client.post("/c/pw-locked/login", data={"password": "teacher-pw"}, follow_redirects=False).status_code == 303
        assert client.get("/c/pw-locked/slides/s1/presenter").status_code == 200
        pw_s2 = client.get("/c/pw-locked/slides/s2/presenter")
        assert pw_s2.status_code == 200
        assert "data-drip-locked-badge" in pw_s2.text

        # Super-admin -> 200 on password course.
        client.cookies.clear()
        assert client.post("/login", data={"password": "admin-secret-key"}, follow_redirects=False).status_code == 303
        assert client.get("/c/pw-locked/slides/s2/presenter").status_code == 200

        # Uncompiled .md-only decks render clean localized fallback without 500.
        en_raw = client.get("/c/pw-en-raw/slides/s1/presenter")
        assert en_raw.status_code == 200
        assert "have not been compiled yet" in en_raw.text
        assert "<iframe" not in en_raw.text

        fr_raw = client.get("/c/pw-fr-raw/slides/s1/presenter")
        assert fr_raw.status_code == 200
        assert "pas encore été compilées" in fr_raw.text
        assert "<iframe" not in fr_raw.text


def test_slides_uncompiled_source_renders_localized_fallback_never_500(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _course_dir_en, entry_en = _create_slides_course(
        tmp_path,
        slug="slides-en-raw",
        language="en",
        include_html=False,
        include_pdf=False,
    )
    _course_dir_fr, entry_fr = _create_slides_course(
        tmp_path,
        slug="slides-fr-raw",
        language="fr",
        include_html=False,
        include_pdf=False,
    )
    config = _build_config(tmp_path, [entry_en, entry_fr])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        en_tab = client.get("/c/slides-en-raw/session/s1?tab=slides")
        assert en_tab.status_code == 200
        assert "have not been compiled yet" in en_tab.text

        assert client.get("/c/slides-en-raw/slides/s1/raw").status_code == 404
        assert client.get("/c/slides-en-raw/download/session/s1/slides.pdf").status_code == 404

        _login_teacher(client, monkeypatch, slug="slides-en-raw")
        en_viewer = client.get("/c/slides-en-raw/slides/s1")
        assert en_viewer.status_code == 200
        assert "have not been compiled yet" in en_viewer.text
        assert "<iframe" not in en_viewer.text

        _login_teacher(client, monkeypatch, slug="slides-fr-raw")
        fr_viewer = client.get("/c/slides-fr-raw/slides/s1")
        assert fr_viewer.status_code == 200
        assert (
            "n&#39;ont pas encore été compilées" in fr_viewer.text
            or "pas encore été compilées" in fr_viewer.text
        )
        assert "<iframe" not in fr_viewer.text


def test_slides_assets_serve_safe_files_and_block_traversal(tmp_path: Path) -> None:
    course_dir, entry = _create_slides_course(tmp_path)
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("TOP SECRET", encoding="utf-8")

    # Symlink escape test (skip only if OS denies creating symlinks).
    assets_dir = course_dir / "sessions" / "s1" / "slides" / "assets"
    symlink_path = assets_dir / "escape.txt"
    symlink_created = False
    try:
        os.symlink(secret_file, symlink_path)
        symlink_created = True
    except OSError:
        symlink_created = False

    config = _build_config(tmp_path, [entry])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        ok = client.get("/c/slides-course/slides/s1/assets/assets/diagram.svg")
        assert ok.status_code == 200
        assert "image/svg+xml" in ok.headers["content-type"]
        assert "<svg" in ok.text

        missing = client.get("/c/slides-course/slides/s1/assets/assets/missing.png")
        assert missing.status_code == 404

        traversal = client.get(
            "/c/slides-course/slides/s1/assets/%2e%2e/%2e%2e/%2e%2e/%2e%2e/secret.txt"
        )
        assert traversal.status_code in {400, 403, 404}
        assert "TOP SECRET" not in traversal.text

        if symlink_created:
            escaped = client.get("/c/slides-course/slides/s1/assets/assets/escape.txt")
            assert escaped.status_code == 403
            assert "TOP SECRET" not in escaped.text


def test_slides_routes_enforce_access_mode_and_drip_locks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_SLIDES_STUDENT_PW", "student-pw")
    monkeypatch.setenv("TEST_SLIDES_DEMO_PW", "demo-pw")
    monkeypatch.setenv("TEST_SLIDES_TEACHER_PW", "teacher-pw")
    _course_dir, entry = _create_slides_course(tmp_path, slug="locked-slides", mode="password")
    config = _build_config(tmp_path, [entry])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        # Unauthenticated visits redirect to course login.
        for path in (
            "/c/locked-slides/slides/s1",
            "/c/locked-slides/slides/s1/raw",
            "/c/locked-slides/slides/s1/assets/assets/diagram.svg",
            "/c/locked-slides/download/session/s1/slides.pdf",
        ):
            resp = client.get(path, follow_redirects=False)
            assert resp.status_code == 303
            assert resp.headers["location"].startswith("/c/locked-slides/login")

        # Student sees s1 inline preview (/raw & PDF), is blocked from Slide Presenter (403),
        # and is blocked from locked s2 slides everywhere.
        login = client.post(
            "/c/locked-slides/login",
            data={"password": "student-pw"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        assert client.get("/c/locked-slides/slides/s1").status_code == 403
        assert client.get("/c/locked-slides/slides/s1/raw").status_code == 200
        assert client.get("/c/locked-slides/slides/s2").status_code == 403
        assert client.get("/c/locked-slides/slides/s2/raw").status_code == 403
        assert (
            client.get("/c/locked-slides/slides/s2/assets/assets/diagram.svg").status_code == 403
        )
        assert client.get("/c/locked-slides/download/session/s2/slides.pdf").status_code == 403

        # Demo role bypasses drip locks on /raw & PDF, but gets 403 on Slide Presenter
        # and sees no launch links or allowfullscreen.
        demo_login = client.post(
            "/c/locked-slides/login",
            data={"password": "demo-pw"},
            follow_redirects=False,
        )
        assert demo_login.status_code == 303
        assert client.get("/c/locked-slides/slides/s1").status_code == 403
        assert client.get("/c/locked-slides/slides/s2").status_code == 403
        assert client.get("/c/locked-slides/slides/s2/raw").status_code == 200
        assert client.get("/c/locked-slides/download/session/s2/slides.pdf").status_code == 200
        demo_tab = client.get("/c/locked-slides/session/s2?tab=slides")
        assert demo_tab.status_code == 200
        assert "Demo mode" in demo_tab.text
        assert 'href="/c/locked-slides/slides/s2"' not in demo_tab.text
        assert "allowfullscreen" not in demo_tab.text.lower()

        # Teacher accesses Slide Presenter for both unlocked and drip-locked slides.
        teacher_login = client.post(
            "/c/locked-slides/login",
            data={"password": "teacher-pw"},
            follow_redirects=False,
        )
        assert teacher_login.status_code == 303
        assert client.get("/c/locked-slides/slides/s1").status_code == 200
        viewer_s2 = client.get("/c/locked-slides/slides/s2")
        assert viewer_s2.status_code == 200
        assert "data-drip-locked-badge" in viewer_s2.text
        assert client.get("/c/locked-slides/slides/s2/raw").status_code == 200
        assert client.get("/c/locked-slides/download/session/s2/slides.pdf").status_code == 200

        # Super-admin also accesses Slide Presenter even on a separate password course.
        client.cookies.clear()
        admin_login = client.post(
            "/login",
            data={"password": "admin-secret-key"},
            follow_redirects=False,
        )
        assert admin_login.status_code == 303
        assert client.get("/c/locked-slides/slides/s2").status_code == 200


def _create_lab_course(
    tmp_path: Path,
    *,
    slug: str = "lab-course",
    mode: str = "public",
) -> tuple[Path, CourseEntry]:
    course_dir = tmp_path / "courses" / slug
    lab_dir = course_dir / "sessions" / "s1" / "lab"
    starter_dir = course_dir / "starter_kit"
    data_dir = course_dir / "data"
    lab_dir.mkdir(parents=True)
    starter_dir.mkdir(parents=True)
    data_dir.mkdir(parents=True)

    # Regular files to include in ZIP.
    (starter_dir / "main.py").write_text('print("hello lab")\n', encoding="utf-8")
    (starter_dir / "nested").mkdir()
    (starter_dir / "nested" / "config.yaml").write_text("ok: true\n", encoding="utf-8")

    # Excluded directories that MUST NOT appear in the ZIP payload.
    for excluded in (".venv", ".git", "__pycache__"):
        excluded_dir = starter_dir / excluded
        excluded_dir.mkdir()
        (excluded_dir / "ignored.txt").write_text("SHOULD NOT BE ZIPPED", encoding="utf-8")

    # Direct file download.
    (data_dir / "sample.json").write_text('{"items": [1, 2, 3]}\n', encoding="utf-8")
    (course_dir / "undeclared.txt").write_text("UNDECLARED SECRET", encoding="utf-8")

    (lab_dir / "lab.md").write_text(
        """---
title: "Lab 1: Practical Setup"
commands:
  - label: "Run tests"
    command: "uv run pytest -v"
  - label: "Check types"
    command: "uv run mypy src"
downloads:
  - label: "Starter Kit (ZIP)"
    path: "starter_kit"
    archive: true
  - label: "Sample Dataset (JSON)"
    path: "data/sample.json"
    archive: false
  - label: "Missing Bonus File"
    path: "data/missing.csv"
    archive: false
---

## Objectives

Complete the **starter kit** exercises.
""",
        encoding="utf-8",
    )

    (course_dir / "course.yaml").write_text(
        "\n".join(
            [
                'schema_version: "1"',
                f'title: "Course {slug}"',
                'language: "en"',
                "defaults:",
                "  first_session_open: true",
                "  unlock_all: false",
                "sessions:",
                "  - id: s1",
                '    title: "Session 1"',
                "    lab: sessions/s1/lab/lab.md",
                "  - id: s2",
                '    title: "Session 2"',
                "    lab: sessions/s1/lab/lab.md",
                "",
            ]
        ),
        encoding="utf-8",
    )

    access = CourseAccessConfig(
        mode=mode,  # type: ignore[arg-type]
        student_password_env="TEST_LAB_STUDENT_PW" if mode == "password" else None,
        demo_password_env="TEST_LAB_DEMO_PW",
    )
    entry = CourseEntry(
        slug=slug,
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir.resolve()),
        listed=True,
        access=access,
    )
    return course_dir, entry


def test_lab_tab_renders_instructions_copyable_commands_and_download_links(
    tmp_path: Path,
) -> None:
    _course_dir, entry = _create_lab_course(tmp_path)
    config = _build_config(tmp_path, [entry])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        resp = client.get("/c/lab-course/session/s1?tab=lab")
        assert resp.status_code == 200
        assert "Objectives" in resp.text
        assert "starter kit" in resp.text
        assert "uv run pytest -v" in resp.text
        assert "uv run mypy src" in resp.text
        assert 'data-copy-target="lab-cmd-0"' in resp.text
        assert 'data-copy-target="lab-cmd-1"' in resp.text
        assert 'href="/c/lab-course/download/session/s1/lab/0"' in resp.text
        assert 'href="/c/lab-course/download/session/s1/lab/1"' in resp.text
        assert "File unavailable" in resp.text
        assert 'href="/c/lab-course/download/session/s1/lab/2"' not in resp.text
        assert "cdn.tailwindcss.com" not in resp.text


def test_lab_file_and_zip_downloads_exclude_internal_dirs(tmp_path: Path) -> None:
    course_dir, entry = _create_lab_course(tmp_path)
    outside_secret = tmp_path / "outside.txt"
    outside_secret.write_text("OUTSIDE SECRET", encoding="utf-8")

    # Add an escaping symlink inside starter_kit if OS allows symlinks.
    symlink_in_zip = course_dir / "starter_kit" / "escape_link.txt"
    try:
        os.symlink(outside_secret, symlink_in_zip)
    except OSError:
        pass

    config = _build_config(tmp_path, [entry])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        # ZIP download by index.
        zip_resp = client.get("/c/lab-course/download/session/s1/lab/0")
        assert zip_resp.status_code == 200
        assert "application/zip" in zip_resp.headers["content-type"]
        assert "attachment;" in zip_resp.headers["content-disposition"]
        assert ".zip" in zip_resp.headers["content-disposition"]

        with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
            names = set(zf.namelist())
            assert "main.py" in names
            assert "nested/config.yaml" in names
            assert all(".venv" not in name for name in names)
            assert all(".git" not in name for name in names)
            assert all("__pycache__" not in name for name in names)
            assert "escape_link.txt" not in names

        # Direct file download by index and by declared relative path.
        file_resp = client.get("/c/lab-course/download/session/s1/lab/1")
        assert file_resp.status_code == 200
        assert "application/json" in file_resp.headers["content-type"]
        assert file_resp.json() == {"items": [1, 2, 3]}
        assert "attachment;" in file_resp.headers["content-disposition"]

        by_path = client.get("/c/lab-course/download/session/s1/lab/data/sample.json")
        assert by_path.status_code == 200
        assert by_path.json() == {"items": [1, 2, 3]}

        # Missing download, out-of-range index, and undeclared files return 404.
        assert client.get("/c/lab-course/download/session/s1/lab/2").status_code == 404
        assert client.get("/c/lab-course/download/session/s1/lab/99").status_code == 404


def test_slides_raw_base_tag_edge_cases_and_course_assets_security(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_ASSET_STU_PW", "stu-pw")
    course_dir = tmp_path / "courses" / "asset-sec"
    slides_dir = course_dir / "slides"
    assets_dir = course_dir / "assets"
    git_dir = course_dir / ".git"
    slides_dir.mkdir(parents=True)
    assets_dir.mkdir(parents=True)
    git_dir.mkdir(parents=True)

    (assets_dir / "diagram.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><text>OK</text></svg>',
        encoding="utf-8",
    )
    (git_dir / "config").write_text("secret", encoding="utf-8")
    (course_dir / ".env").write_text("KEY=SECRET", encoding="utf-8")
    outside_secret = tmp_path / "outside-secret.svg"
    outside_secret.write_text("<svg>SECRET</svg>", encoding="utf-8")
    try:
        os.symlink(outside_secret, assets_dir / "escape.svg")
    except OSError:
        pass

    # Slide 1 has no <head> tag; Slide 2 already has a <base> tag.
    (slides_dir / "s1.html").write_text(
        "<html><body><img src='badge.svg'></body></html>",
        encoding="utf-8",
    )
    (slides_dir / "s2.html").write_text(
        '<!doctype html><html><head><base href="https://example.invalid/"></head><body>ok</body></html>',
        encoding="utf-8",
    )
    (course_dir / "course.yaml").write_text(
        """\
schema_version: "1"
title: "Asset Security"
language: "en"
defaults:
  unlock_all: true
sessions:
  - id: s1
    title: "No head"
    slides:
      html: slides/s1.html
  - id: s2
    title: "Existing base"
    slides:
      html: slides/s2.html
""",
        encoding="utf-8",
    )

    entry = CourseEntry(
        slug="asset-sec",
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir.resolve()),
        listed=True,
        access=CourseAccessConfig(mode="password", student_password_env="TEST_ASSET_STU_PW"),
    )
    config = _build_config(tmp_path, [entry])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        # Unauthenticated request to password-mode course asset redirects to login.
        unauth = client.get("/c/asset-sec/assets/assets/diagram.svg", follow_redirects=False)
        assert unauth.status_code == 303
        assert unauth.headers["location"].startswith("/c/asset-sec/login")

        assert (
            client.post(
                "/c/asset-sec/login",
                data={"password": "stu-pw"},
                follow_redirects=False,
            ).status_code
            == 303
        )

        # Slide without <head> still gets <base> injected cleanly.
        s1_raw = client.get("/c/asset-sec/slides/s1/raw")
        assert s1_raw.status_code == 200
        assert '<head><base href="/c/asset-sec/slides/s1/assets/"></head>' in s1_raw.text

        # Slide with existing <base> does NOT get double-injected.
        s2_raw = client.get("/c/asset-sec/slides/s2/raw")
        assert s2_raw.status_code == 200
        assert s2_raw.text.lower().count("<base") == 1

        # Valid course asset returns 200 SVG.
        ok = client.get("/c/asset-sec/assets/assets/diagram.svg")
        assert ok.status_code == 200
        assert "image/svg+xml" in ok.headers["content-type"]

        # Hidden files, .git, traversal, and escaping symlinks are rejected with 403.
        assert client.get("/c/asset-sec/assets/.git/config").status_code == 403
        assert client.get("/c/asset-sec/assets/.env").status_code == 403
        assert client.get("/c/asset-sec/assets/%2e%2e/outside-secret.svg").status_code == 403
        if (assets_dir / "escape.svg").is_symlink():
            assert client.get("/c/asset-sec/assets/assets/escape.svg").status_code == 403
        assert client.get("/c/asset-sec/assets/assets/missing.svg").status_code == 404
        undeclared = client.get("/c/lab-course/download/session/s1/lab/undeclared.txt")
        assert undeclared.status_code == 404
        assert "UNDECLARED SECRET" not in undeclared.text

        # Traversal attempts return 403/404 and never leak host files.
        traversal = client.get(
            "/c/lab-course/download/session/s1/lab/%2e%2e/%2e%2e/outside.txt"
        )
        assert traversal.status_code in {400, 403, 404}
        assert "OUTSIDE SECRET" not in traversal.text


def test_lab_downloads_enforce_access_mode_and_drip_locks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_LAB_STUDENT_PW", "student-pw")
    monkeypatch.setenv("TEST_LAB_DEMO_PW", "demo-pw")
    _course_dir, entry = _create_lab_course(tmp_path, slug="locked-lab", mode="password")
    config = _build_config(tmp_path, [entry])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        unauth = client.get("/c/locked-lab/download/session/s1/lab/0", follow_redirects=False)
        assert unauth.status_code == 303
        assert unauth.headers["location"].startswith("/c/locked-lab/login")

        client.post(
            "/c/locked-lab/login",
            data={"password": "student-pw"},
            follow_redirects=False,
        )
        assert client.get("/c/locked-lab/download/session/s1/lab/0").status_code == 200
        assert client.get("/c/locked-lab/download/session/s2/lab/0").status_code == 403

        client.post(
            "/c/locked-lab/login",
            data={"password": "demo-pw"},
            follow_redirects=False,
        )
        assert client.get("/c/locked-lab/download/session/s2/lab/0").status_code == 200


def test_slides_raw_protects_speaker_notes_and_blocks_native_presenter_for_students(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import re

    monkeypatch.setenv("TEST_SLIDES_STUDENT_PW", "student-pw")
    monkeypatch.setenv("TEST_SLIDES_DEMO_PW", "demo-pw")
    monkeypatch.setenv("TEST_SLIDES_TEACHER_PW", "teacher-pw")
    course_dir, entry = _create_slides_course(tmp_path, slug="notes-sec", mode="password")
    deck_html = course_dir / "sessions" / "s1" / "slides" / "deck.html"
    deck_html.write_text(
        "<!DOCTYPE html><html><head><title>Deck</title></head><body>"
        "<section><h1>Slide 1</h1></section>"
        '<div class="bespoke-marp-note" data-index="0">'
        "<p>PRIVATE EXAM HINT</p>"
        '<div class="nested-note">NESTED SECRET</div>'
        "</div>"
        '<div class="extra bespoke-marp-note other" data-index="1">SECOND SECRET</div>'
        '<div class="bespoke-marp-note-keep">PUBLIC SIBLING</div>'
        '<div class="bespoke-marp-osc"><button data-bespoke-marp-osc="presenter">P</button></div>'
        "</body></html>",
        encoding="utf-8",
    )
    config = _build_config(tmp_path, [entry])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        # Student: ?view=presenter -> 403, /raw strips notes, ?embed=preview injects guard script.
        assert (
            client.post("/c/notes-sec/login", data={"password": "student-pw"}, follow_redirects=False).status_code
            == 303
        )
        assert client.get("/c/notes-sec/slides/s1/raw?view=presenter").status_code == 403
        assert client.get("/c/notes-sec/slides/s1/raw?embed=preview&view=PRESENTER&sync=1").status_code == 403

        raw_student = client.get("/c/notes-sec/slides/s1/raw")
        assert raw_student.status_code == 200
        assert "PRIVATE EXAM HINT" not in raw_student.text
        assert "NESTED SECRET" not in raw_student.text
        assert "SECOND SECRET" not in raw_student.text
        assert "PUBLIC SIBLING" in raw_student.text
        assert "bespoke-marp-osc" in raw_student.text
        assert '<base href="/c/notes-sec/slides/s1/assets/">' in raw_student.text
        assert "slide-embed-guard.js" not in raw_student.text

        preview_student = client.get("/c/notes-sec/slides/s1/raw?embed=preview")
        assert preview_student.status_code == 200
        assert "PRIVATE EXAM HINT" not in preview_student.text
        assert "NESTED SECRET" not in preview_student.text
        assert "SECOND SECRET" not in preview_student.text
        assert "PUBLIC SIBLING" in preview_student.text
        assert '<script src="/static/js/slide-embed-guard.js"></script>' in preview_student.text
        for match in re.finditer(r"<script\b([^>]*)>(.*?)</script>", preview_student.text, re.IGNORECASE | re.DOTALL):
            assert "src=" in match.group(1).lower()

        # Demo role is also non-manager: blocked from ?view=presenter and notes stripped.
        assert (
            client.post("/c/notes-sec/login", data={"password": "demo-pw"}, follow_redirects=False).status_code
            == 303
        )
        assert client.get("/c/notes-sec/slides/s1/raw?view=presenter").status_code == 403
        assert "PRIVATE EXAM HINT" not in client.get("/c/notes-sec/slides/s1/raw?embed=preview").text

        # Teacher keeps speaker notes and can access ?view=presenter.
        assert (
            client.post("/c/notes-sec/login", data={"password": "teacher-pw"}, follow_redirects=False).status_code
            == 303
        )
        raw_teacher = client.get("/c/notes-sec/slides/s1/raw")
        assert raw_teacher.status_code == 200
        assert "PRIVATE EXAM HINT" in raw_teacher.text
        assert "NESTED SECRET" in raw_teacher.text
        assert "SECOND SECRET" in raw_teacher.text
        assert client.get("/c/notes-sec/slides/s1/raw?view=presenter").status_code == 200
        presenter_teacher = client.get("/c/notes-sec/slides/s1/raw?embed=presenter")
        assert presenter_teacher.status_code == 200
        assert "PRIVATE EXAM HINT" in presenter_teacher.text
        assert "slide-embed-guard.js" not in presenter_teacher.text


def test_slide_presenter_and_window_inherit_tokens_fonts_and_course_theme(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import re

    course_dir, entry = _create_slides_course(tmp_path, slug="themed-slides", language="en")
    course_yaml = course_dir / "course.yaml"
    course_yaml.write_text(
        course_yaml.read_text(encoding="utf-8")
        + 'theme:\n  accent: "#991b1b"\n  accent_dark: "#fda4af"\n  font: "sans"\n',
        encoding="utf-8",
    )
    config = _build_config(tmp_path, [entry])
    settings = _dev_settings(tmp_path)

    with TestClient(create_app(config, settings)) as client:
        _login_teacher(client, monkeypatch, slug="themed-slides")
        for route in (
            "/c/themed-slides/slides/s1",
            "/c/themed-slides/slides/s1/presenter",
        ):
            resp = client.get(route)
            assert resp.status_code == 200, route
            html = resp.text

            # <html> declares dark mode and active Course font preset.
            html_tag = re.search(r"<html\b[^>]*>", html, re.IGNORECASE)
            assert html_tag is not None, route
            assert 'data-theme="dark"' in html_tag.group(0), route
            assert 'data-font="sans"' in html_tag.group(0), route

            # fonts.css and tokens.css load strictly before slide-presenter.css.
            fonts_idx = html.find('href="/static/css/fonts.css"')
            tokens_idx = html.find('href="/static/css/tokens.css"')
            presenter_idx = html.find('href="/static/css/slide-presenter.css"')
            assert fonts_idx != -1, f"Missing fonts.css on {route}"
            assert tokens_idx != -1, f"Missing tokens.css on {route}"
            assert presenter_idx != -1, f"Missing slide-presenter.css on {route}"
            assert fonts_idx < tokens_idx < presenter_idx, f"Wrong CSS order on {route}"

            # <body> emits active Course Theme CSS custom properties; no other inline styles.
            body_styles = re.findall(r'<body\b[^>]*\sstyle="([^"]*)"', html, re.IGNORECASE)
            assert len(body_styles) == 1, route
            body_style = body_styles[0].lower()
            assert "--accent: #991b1b;" in body_style, route
            assert "--accent-dark: #fda4af;" in body_style, route
            assert "--accent-ink: #ffffff;" in body_style, route
            assert "--accent-dark-ink: #1c1917;" in body_style, route
            all_styles = re.findall(r'\sstyle="([^"]*)"', html, re.IGNORECASE)
            assert all_styles == body_styles, f"Unexpected inline styles on {route}: {all_styles}"

            # Zero external CDN URLs or inline <style> tags.
            assert "<style" not in html.lower(), route
            assert not re.search(r"""(?:src|href)\s*=\s*["']https?://""", html, re.IGNORECASE), route


def test_slide_presenter_css_uses_design_tokens_accessible_dark_accent_and_ergonomic_targets() -> None:
    import re

    from polymd.config import accessible_ink, compute_accessible_dark_accent, contrast_ratio

    css_path = (
        Path(__file__).resolve().parent.parent
        / "src"
        / "polymd"
        / "web"
        / "static"
        / "css"
        / "slide-presenter.css"
    )
    css = css_path.read_text(encoding="utf-8")

    # Zero external URLs and zero legacy hardcoded presenter blue accents.
    assert "http://" not in css.lower()
    assert "https://" not in css.lower()
    for legacy_blue in ("#60a5fa", "#93c5fd", "rgba(96, 165, 250"):
        assert legacy_blue not in css.lower(), f"Hardcoded legacy accent remains: {legacy_blue}"

    # Inherits dark Course Theme accent and typography tokens from tokens.css.
    assert "var(--accent-dark)" in css
    assert "var(--accent-dark-ink)" in css
    assert "var(--font-sans)" in css
    assert "var(--font-mono)" in css
    assert "font-variant-numeric: tabular-nums" in css

    # Preserves auto-hide HUD and deep dark projector stage semantics.
    assert '[data-hud-visible="false"] .sp-hud' in css

    # Comfortable target dimensions: >= 36px (var(--target-desktop)) desktop, >= 44px touch.
    assert "var(--target-desktop)" in css
    assert "var(--target-touch)" in css
    coarse_block = re.search(r"@media\s*\(\s*pointer\s*:\s*coarse\s*\)\s*\{", css)
    assert coarse_block is not None, "Missing @media (pointer: coarse) touch target block"
    assert "touch-action: manipulation" in css
    assert "prefers-reduced-motion: reduce" in css

    # Verify ink/surface tokens from tokens.css remain WCAG AA (>= 4.5:1) with dynamic dark accents.
    tokens_css = (css_path.parent / "tokens.css").read_text(encoding="utf-8")
    assert "--bg-card: #1c1b18;" in tokens_css
    assert "--ink: #f5f3ef;" in tokens_css
    assert "--ink-muted: #c9c3b8;" in tokens_css
    assert "--target-desktop: 2.25rem;" in tokens_css
    assert "--target-touch: 2.75rem;" in tokens_css

    surface = "#1c1b18"
    assert contrast_ratio("#f5f3ef", surface) >= 4.5
    assert contrast_ratio("#c9c3b8", surface) >= 4.5
    for base_accent in ("#1e3a8a", "#991b1b", "#065f46", "#6d28d9"):
        dark_accent = compute_accessible_dark_accent(base_accent, surface=surface)
        dark_ink = accessible_ink(dark_accent)
        assert contrast_ratio(dark_accent, surface) >= 4.5
        assert contrast_ratio(dark_ink, dark_accent) >= 4.5




