"""End-to-end HTTP tests for FastAPI app factory, /healthz, catalog, offline assets, and a11y."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from polymd.config import (
    ConfigValidationError,
    CourseAccessConfig,
    CourseEntry,
    LocalCourseSource,
    PlatformConfig,
    PolymdConfig,
    RuntimeSettings,
)
from polymd.db import create_db_engine, run_migrations
from polymd.sync import CourseSyncService, SyncResult
from polymd.web import create_app


def _write_local_course(root: Path, *, slug: str, title: str, language: str = "en") -> Path:
    course_dir = root / slug
    course_dir.mkdir(parents=True, exist_ok=True)
    (course_dir / "course.yaml").write_text(
        "\n".join(
            [
                'schema_version: "1"',
                f'title: "{title}"',
                f'code: "{slug.upper()}"',
                f'subtitle: "Subtitle for {title}"',
                f'description: "Description for {title}"',
                f'language: "{language}"',
                "sessions:",
                "  - id: s1",
                '    title: "Introduction"',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return course_dir


def _build_config(
    tmp_path: Path,
    courses: list[CourseEntry],
    *,
    title: str = "PolyMD Test Academy",
    subtitle: str = "Self-hosted Markdown courses",
    default_language: str = "en",
    sync_on_startup: bool = False,
) -> PolymdConfig:
    return PolymdConfig(
        platform=PlatformConfig(
            title=title,
            subtitle=subtitle,
            default_language=default_language,  # type: ignore[arg-type]
            data_dir=str(tmp_path / "data"),
            sync_on_startup=sync_on_startup,
        ),
        courses=courses,
    )


def _dev_settings(tmp_path: Path) -> RuntimeSettings:
    return RuntimeSettings(
        env="development",
        auth_secret_key="dev-secret-key-with-at-least-thirty-two-bytes!",
        polymd_admin_key="admin-test-key",
        database_url=f"sqlite:///{(tmp_path / 'data' / 'test.db').resolve().as_posix()}",
    )


def test_healthz_returns_200_with_security_headers(tmp_path: Path) -> None:
    config = _build_config(tmp_path, [])
    app = create_app(config, _dev_settings(tmp_path))

    with TestClient(app) as client:
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "SAMEORIGIN"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_create_app_enforces_production_secret_guard(tmp_path: Path) -> None:
    config = _build_config(tmp_path, [])
    weak_prod_settings = RuntimeSettings(
        env="production",
        auth_secret_key="too-short",
        polymd_admin_key="",
        database_url=f"sqlite:///{(tmp_path / 'data' / 'prod.db').resolve().as_posix()}",
    )

    with pytest.raises(ConfigValidationError):
        create_app(config, weak_prod_settings)


def test_create_app_runs_migrations_and_startup_sync(tmp_path: Path) -> None:
    course_dir = _write_local_course(tmp_path, slug="intro-py", title="Intro Python")
    course = CourseEntry(
        slug="intro-py",
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
        listed=True,
    )
    config = _build_config(tmp_path, [course], sync_on_startup=True)
    settings = _dev_settings(tmp_path)

    class _SpySyncService(CourseSyncService):
        def __init__(self, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
            super().__init__(*args, **kwargs)
            self.called_slugs: list[str] = []

        def sync_all(self, cfg: PolymdConfig) -> dict[str, SyncResult]:
            self.called_slugs = [c.slug for c in cfg.courses]
            return {
                c.slug: SyncResult(
                    course_slug=c.slug,
                    source_type="local",
                    status="local",
                    course_root=course_dir,
                )
                for c in cfg.courses
            }

    assert settings.database_url is not None
    run_migrations(settings.database_url)
    tmp_engine = create_db_engine(settings.database_url)
    try:
        from polymd.db import SyncStateRepository, create_session_factory

        spy = _SpySyncService(
            config.platform.data_dir,
            SyncStateRepository(create_session_factory(tmp_engine)),
        )
        app = create_app(config, settings, sync_service=spy)
        with TestClient(app) as client:
            assert client.get("/healthz").status_code == 200
            assert spy.called_slugs == ["intro-py"]
            # App state exposes core collaborators for downstream routers.
            state = app.state.polymd
            assert state.config.platform.title == "PolyMD Test Academy"
            assert state.sync_repo is not None
            assert state.quiz_repo is not None
            assert state.drip_repo is not None
            assert isinstance(state.manifest_cache, dict)
    finally:
        tmp_engine.dispose()


def test_create_app_skips_startup_sync_when_disabled(tmp_path: Path) -> None:
    course_dir = _write_local_course(tmp_path, slug="intro-py", title="Intro Python")
    course = CourseEntry(
        slug="intro-py",
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
        listed=True,
    )
    config = _build_config(tmp_path, [course], sync_on_startup=False)
    settings = _dev_settings(tmp_path)
    app = create_app(config, settings)

    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        # DB tables created automatically by create_app startup migrations.
        assert app.state.polymd.sync_repo.list_states() == []


def test_catalog_lists_only_listed_courses_and_localizes(tmp_path: Path) -> None:
    public_dir = _write_local_course(tmp_path, slug="public-math", title="Linear Algebra", language="en")
    hidden_dir = _write_local_course(
        tmp_path, slug="private-cohort", title="Secret Bootcamp 2026", language="fr"
    )
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="public-math",
                source=LocalCourseSource(path=str(public_dir), resolved_path=public_dir),
                listed=True,
            ),
            CourseEntry(
                slug="private-cohort",
                source=LocalCourseSource(path=str(hidden_dir), resolved_path=hidden_dir),
                listed=False,
                access=CourseAccessConfig(
                    mode="password",
                    student_password_env="COHORT_PASS",
                ),
            ),
        ],
        title="PolyMD FR Portal",
        subtitle="Plateforme pédagogique Markdown",
        default_language="fr",
    )

    with TestClient(create_app(config, _dev_settings(tmp_path))) as client:
        response = client.get("/")

    assert response.status_code == 200
    html = response.text
    assert '<html lang="fr">' in html
    assert "PolyMD FR Portal" in html
    assert "Plateforme pédagogique Markdown" in html
    assert "Linear Algebra" in html
    assert "/c/public-math" in html
    assert "Secret Bootcamp 2026" not in html
    assert "private-cohort" not in html
    assert "1 cours disponible" in html


def test_catalog_accessibility_landmarks_and_zero_external_cdns(tmp_path: Path) -> None:
    course_dir = _write_local_course(tmp_path, slug="demo", title="Demo Course")
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="demo",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
                listed=True,
            )
        ],
    )

    with TestClient(create_app(config, _dev_settings(tmp_path))) as client:
        response = client.get("/")
        assert response.status_code == 200
        html = response.text

        # Semantic HTML5 landmarks and skip-to-content link.
        assert "<header" in html
        assert "<nav" in html
        assert '<main id="main-content"' in html
        assert "<footer" in html
        assert 'href="#main-content"' in html

        # Zero external CDN URLs.
        forbidden_cdns = (
            "cdn.tailwindcss.com",
            "cdn.jsdelivr.net",
            "unpkg.com",
            "fonts.googleapis.com",
            "cdnjs.cloudflare.com",
        )
        for cdn in forbidden_cdns:
            assert cdn not in html, f"External CDN URL leaked into HTML: {cdn}"
        assert not re.search(r'(?:src|href)=["\']https?://', html)

        # Every local /static/ asset referenced in HTML serves 200 OK.
        static_refs = set(re.findall(r'(?:src|href)=["\'](/static/[^"\']+)["\']', html))
        assert static_refs, "HTML should reference local /static/ assets"
        for ref in sorted(static_refs):
            asset_resp = client.get(ref)
            assert asset_resp.status_code == 200, f"Missing static asset: {ref}"
            assert len(asset_resp.content) > 0, f"Empty static asset: {ref}"


def test_all_vendored_offline_assets_are_served_and_clean(tmp_path: Path) -> None:
    config = _build_config(tmp_path, [])
    required_assets = [
        "/static/vendor/tailwind/tailwind.min.css",
        "/static/vendor/alpine/alpine.min.js",
        "/static/vendor/lucide/lucide.min.js",
        "/static/vendor/katex/katex.min.css",
        "/static/vendor/katex/katex.min.js",
        "/static/vendor/katex/auto-render.min.js",
        "/static/vendor/mermaid/mermaid.min.js",
        "/static/css/polymd.css",
        "/static/js/polymd.js",
    ]
    with TestClient(create_app(config, _dev_settings(tmp_path))) as client:
        for asset in required_assets:
            resp = client.get(asset)
            assert resp.status_code == 200, f"Asset not served: {asset}"
            assert len(resp.content) > 200, f"Asset unexpectedly tiny: {asset}"

        katex_css = client.get("/static/vendor/katex/katex.min.css").text
        assert "http://" not in katex_css and "https://" not in katex_css
        font_refs = re.findall(r"url\((fonts/[^)]+)\)", katex_css)
        assert font_refs, "Expected local KaTeX font references"
        for font_ref in font_refs:
            font_resp = client.get(f"/static/vendor/katex/{font_ref}")
            assert font_resp.status_code == 200, f"Missing KaTeX font: {font_ref}"

        polymd_css = client.get("/static/css/polymd.css").text
        assert ":focus-visible" in polymd_css
        assert "prefers-reduced-motion" in polymd_css
        assert "http://" not in polymd_css and "https://" not in polymd_css


def test_unknown_route_returns_accessible_404_page(tmp_path: Path) -> None:
    config = _build_config(tmp_path, [])
    with TestClient(create_app(config, _dev_settings(tmp_path))) as client:
        resp = client.get("/does-not-exist")

    assert resp.status_code == 404
    assert '<main id="main-content"' in resp.text
    assert "404" in resp.text
