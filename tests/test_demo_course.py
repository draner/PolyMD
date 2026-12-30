"""End-to-end validation and HTTP integration tests for examples/demo-course and polymd.yaml.example."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from polymd.cli import app
from polymd.config import (
    CourseEntry,
    GitCourseSource,
    LocalCourseSource,
    PlatformConfig,
    PolymdConfig,
    RuntimeSettings,
    load_platform_config,
)
from polymd.db import SyncStateRepository, create_db_engine, create_session_factory, run_migrations
from polymd.sync import CourseSyncService
from polymd.web import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_COURSE_DIR = REPO_ROOT / "examples" / "demo-course"
EXAMPLE_CONFIG_PATH = REPO_ROOT / "polymd.yaml.example"

FORBIDDEN_CDNS = (
    "cdn.tailwindcss.com",
    "cdn.jsdelivr.net",
    "unpkg.com",
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "cdnjs.cloudflare.com",
)


_LICENSE_COMMENT_RE = re.compile(
    r"/\*!!\s*License:\s*https://unpkg\.com/@marp-team/marp-cli@[^*\s]+/lib/bespoke\.js\.LICENSE\.txt\s*\*/"
)


def _assert_no_external_cdns(html: str, *, route: str) -> None:
    sanitized = _LICENSE_COMMENT_RE.sub("", html)
    for cdn in FORBIDDEN_CDNS:
        assert cdn not in sanitized, f"Forbidden CDN '{cdn}' found on {route}"
    assert not re.search(r'<script[^>]+src=["\']https?://', sanitized, re.IGNORECASE), (
        f"External script URL found on {route}"
    )
    assert not re.search(r'<link[^>]+href=["\']https?://', sanitized, re.IGNORECASE), (
        f"External stylesheet/link URL found on {route}"
    )
    assert not re.search(r'<img[^>]+src=["\']https?://', sanitized, re.IGNORECASE), (
        f"External image URL found on {route}"
    )
    assert not re.search(r'url\(["\']?https?://', sanitized, re.IGNORECASE), (
        f"External CSS url() found on {route}"
    )


def _make_demo_app_inputs(tmp_path: Path) -> tuple[PolymdConfig, RuntimeSettings]:
    data_dir = tmp_path / "data"
    config = PolymdConfig(
        platform=PlatformConfig(
            title="PolyMD Demo Portal",
            subtitle="Showcase",
            default_language="en",
            data_dir=str(data_dir),
            sync_on_startup=False,
        ),
        courses=[
            CourseEntry(
                slug="demo-course",
                source=LocalCourseSource(
                    path=str(DEMO_COURSE_DIR),
                    resolved_path=DEMO_COURSE_DIR.resolve(),
                ),
                listed=True,
            )
        ],
    )
    settings = RuntimeSettings(
        env="development",
        cookie_secure=False,
        auth_secret_key="demo-course-test-secret-key-at-least-32-bytes!",
        polymd_admin_key="demo-admin-key",
        database_url=f"sqlite:///{(data_dir / 'demo.db').resolve().as_posix()}",
    )
    return config, settings


def test_demo_course_passes_strict_cli_validation() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["validate", "--strict", str(DEMO_COURSE_DIR)])

    assert result.exit_code == 0, result.output
    assert "0 error(s), 0 warning(s)." in result.output


def test_polymd_yaml_example_loads_with_env_refs_only_and_syncs_local_demo(tmp_path: Path) -> None:
    raw_text = EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8")
    # Ensure no obvious hardcoded credential patterns appear.
    for forbidden in ("ghp_", "glpat-", "sk-", "AKIA", "BEGIN OPENSSH PRIVATE KEY"):
        assert forbidden not in raw_text

    config = load_platform_config(EXAMPLE_CONFIG_PATH)
    git_courses = [c for c in config.courses if isinstance(c.source, GitCourseSource)]
    local_courses = [c for c in config.courses if isinstance(c.source, LocalCourseSource)]

    assert any(c.access.mode == "public" for c in git_courses)
    assert any(
        c.access.mode == "password"
        and c.source.token_env is not None
        and c.access.student_password_env is not None
        and c.webhook_secret_env is not None
        for c in git_courses
        if isinstance(c.source, GitCourseSource)
    )
    demo_entry = config.get_course("demo-course")
    assert demo_entry is not None
    assert isinstance(demo_entry.source, LocalCourseSource)
    assert demo_entry.source.resolved_path == DEMO_COURSE_DIR.resolve()
    assert len(local_courses) >= 1

    # Confirm CourseSyncService recognizes the local demo-course entry cleanly.
    db_url = f"sqlite:///{(tmp_path / 'sync.db').resolve().as_posix()}"
    run_migrations(db_url)
    engine = create_db_engine(db_url)
    try:
        repo = SyncStateRepository(create_session_factory(engine))
        sync_service = CourseSyncService(tmp_path / "data", repo)
        sync_result = sync_service.sync_course(demo_entry)
        assert sync_result.status == "local"
        assert sync_result.source_type == "local"
        assert sync_result.course_root == DEMO_COURSE_DIR.resolve()
    finally:
        engine.dispose()


def test_demo_course_all_routes_render_200_with_zero_external_cdns(tmp_path: Path) -> None:
    config, settings = _make_demo_app_inputs(tmp_path)
    app_instance = create_app(config, settings, run_startup_sync=False)

    html_routes = (
        "/",
        "/c/demo-course",
        "/c/demo-course/session/s1",
        "/c/demo-course/session/s1?tab=lesson",
        "/c/demo-course/session/s1?tab=slides",
        "/c/demo-course/session/s1?tab=lab",
        "/c/demo-course/session/s1?tab=quiz",
        "/c/demo-course/session/s1?tab=solution",
        "/c/demo-course/session/s2?tab=lesson",
        "/c/demo-course/session/s2?tab=slides",
        "/c/demo-course/session/s2?tab=solution",
        "/c/demo-course/slides/s1/raw",
        "/c/demo-course/slides/s2/raw",
        "/c/demo-course/resources",
        "/c/demo-course/assessments",
    )

    with TestClient(app_instance) as client:
        health = client.get("/healthz")
        assert health.status_code == 200

        # Anonymous visitors cannot open the teacher-only Slide Presenter stage or presenter window.
        for presenter_route in (
            "/c/demo-course/slides/s1",
            "/c/demo-course/slides/s2",
            "/c/demo-course/slides/s1/presenter",
            "/c/demo-course/slides/s2/presenter",
        ):
            blocked = client.get(presenter_route)
            assert blocked.status_code == 403
            _assert_no_external_cdns(blocked.text, route=presenter_route)

        # Super-admin can open the Dual-screen Presenter Window with zero external CDNs.
        admin_login = client.post("/login", data={"password": "demo-admin-key"}, follow_redirects=False)
        assert admin_login.status_code == 303
        for presenter_route in (
            "/c/demo-course/slides/s1/presenter",
            "/c/demo-course/slides/s2/presenter",
        ):
            allowed = client.get(presenter_route)
            assert allowed.status_code == 200, f"Route {presenter_route} returned {allowed.status_code}"
            _assert_no_external_cdns(allowed.text, route=presenter_route)
        client.cookies.clear()

        for route in html_routes:
            resp = client.get(route)
            assert resp.status_code == 200, f"Route {route} returned {resp.status_code}"
            _assert_no_external_cdns(resp.text, route=route)

        asset_resp = client.get("/c/demo-course/slides/s1/assets/images/badge.svg")
        assert asset_resp.status_code == 200
        assert "POLY-101" in asset_resp.text

        # Anonymous visitors on /raw never receive private Marp speaker-note divs
        # and cannot open Marp's native ?view=presenter popup.
        for sid in ("s1", "s2"):
            raw_resp = client.get(f"/c/demo-course/slides/{sid}/raw")
            assert raw_resp.status_code == 200
            _assert_no_external_cdns(raw_resp.text, route=f"/c/demo-course/slides/{sid}/raw")
            assert not re.search(r'<div[^>]*class="[^"]*\bbespoke-marp-note\b', raw_resp.text)
            assert len(re.findall(r"<section\b", raw_resp.text)) >= 5
            base_href = f"/c/demo-course/slides/{sid}/assets/"
            assert f'<base href="{base_href}">' in raw_resp.text
            assert client.get(f"/c/demo-course/slides/{sid}/raw?view=presenter").status_code == 403

        # Managers (super-admin) still receive .bespoke-marp-note speaker-note divs on /raw.
        admin_login = client.post("/login", data={"password": "demo-admin-key"}, follow_redirects=False)
        assert admin_login.status_code == 303
        for sid in ("s1", "s2"):
            mgr_raw = client.get(f"/c/demo-course/slides/{sid}/raw")
            assert mgr_raw.status_code == 200
            assert re.search(r'<div[^>]*class="[^"]*\bbespoke-marp-note\b', mgr_raw.text)
        client.cookies.clear()

        from urllib.parse import urljoin

        resolved_badge = urljoin("/c/demo-course/slides/s1/assets/", "images/badge.svg")
        assert client.get(resolved_badge).status_code == 200

        # Rendered Markdown HTML views rewrite local relative images to /c/{slug}/assets/...
        for md_route in (
            "/c/demo-course/session/s1?tab=lesson",
            "/c/demo-course/session/s1?tab=solution",
            "/c/demo-course/resources",
        ):
            page_html = client.get(md_route).text
            assert 'src="../assets/architecture.svg"' not in page_html, (
                f"Unrewritten relative image src found on {md_route}"
            )
            assert 'src="/c/demo-course/assets/assets/architecture.svg"' in page_html, (
                f"Expected rewritten course asset URL on {md_route}"
            )
        course_img = client.get("/c/demo-course/assets/assets/architecture.svg")
        assert course_img.status_code == 200
        assert "image/svg+xml" in course_img.headers["content-type"]

        # Assessments Cohort Report shows tied rank #1, #1, #3 cleanly.
        assessments_html = client.get("/c/demo-course/assessments").text
        assert "Team Alpha" in assessments_html
        assert "Team Beta" in assessments_html
        assert "Team Gamma" in assessments_html
        assert "18 / 20" in assessments_html
        assert "15.5 / 20" in assessments_html
        rank_badges = re.findall(r'class="sas-rank-badge sas-mono tabular-nums">#(\d+)<', assessments_html)
        assert rank_badges[:3] == ["1", "1", "3"]
        assert "<script>" not in assessments_html
        # Single-attempt notice should appear once (in the warning alert banner).
        assert assessments_html.count("Single attempt only") == 1


def test_demo_course_downloads_collection_search_and_quiz_grading(tmp_path: Path) -> None:
    config, settings = _make_demo_app_inputs(tmp_path)
    app_instance = create_app(config, settings, run_startup_sync=False)

    with TestClient(app_instance) as client:
        # Standalone Markdown downloads embed local SVG as Base64 Data URI.
        lesson_md = client.get("/c/demo-course/download/session/s1/lesson")
        assert lesson_md.status_code == 200
        assert "data:image/svg+xml;base64," in lesson_md.text

        solution_md = client.get("/c/demo-course/download/session/s1/solution")
        assert solution_md.status_code == 200
        assert "data:image/svg+xml;base64," in solution_md.text

        page_md = client.get("/c/demo-course/download/page/cheatsheet")
        assert page_md.status_code == 200
        assert "data:image/svg+xml;base64," in page_md.text

        # Precompiled PDF slide decks.
        for sid in ("s1", "s2"):
            pdf_resp = client.get(f"/c/demo-course/download/session/{sid}/slides.pdf")
            assert pdf_resp.status_code == 200
            assert pdf_resp.headers["content-type"].startswith("application/pdf")
            assert pdf_resp.content.startswith(b"%PDF-")
            assert b"%%EOF" in pdf_resp.content
            assert len(pdf_resp.content) > 5000

        # Lab direct file and ZIP archive downloads.
        json_resp = client.get(
            "/c/demo-course/download/session/s1/lab/labs/data/sample_metrics.json"
        )
        assert json_resp.status_code == 200
        assert json_resp.json()["cohort"] == "2026"

        zip_resp = client.get("/c/demo-course/download/session/s1/lab/0")
        assert zip_resp.status_code == 200
        assert zip_resp.headers["content-type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
            names = set(zf.namelist())
        assert "pyproject.toml" in names
        assert "src/greeter.py" in names

        # Collection item and Cohort Report downloads.
        item_md = client.get(
            "/c/demo-course/download/collection/references/pydantic-schemas.md"
        )
        assert item_md.status_code == 200
        assert "Pydantic v2" in item_md.text

        report_md = client.get("/c/demo-course/download/report/team-alpha")
        assert report_md.status_code == 200
        assert "Detailed Feedback" in report_md.text
        assert "<script" not in report_md.text.lower()

        # Collection search API: accent-folded query, category, and tag filters.
        accent_search = client.get(
            "/api/c/demo-course/collections/references/search",
            params={"q": "pedagogie"},
        )
        assert accent_search.status_code == 200
        assert [i["id"] for i in accent_search.json()["items"]] == ["REF-03"]

        cat_search = client.get(
            "/api/c/demo-course/collections/references/search",
            params={"category": "authoring"},
        )
        assert cat_search.status_code == 200
        assert [i["id"] for i in cat_search.json()["items"]] == ["REF-02"]

        tag_search = client.get(
            "/api/c/demo-course/collections/references/search",
            params={"tag": "schemas"},
        )
        assert tag_search.status_code == 200
        assert [i["id"] for i in tag_search.json()["items"]] == ["REF-01"]

        # Formative Session 1 quiz allows repeat attempts and grades server-side.
        quiz_payload = {
            "session_id": "s1",
            "student_name": "Alice Martin",
            "answers": {"1": "B", "2": "C", "3": "A"},
        }
        q1 = client.post("/api/c/demo-course/quiz/submit", json=quiz_payload)
        assert q1.status_code == 200
        assert q1.json()["score"] == 3.0
        assert q1.json()["total"] == 3.0
        assert q1.json()["percentage"] == 100.0
        q2 = client.post("/api/c/demo-course/quiz/submit", json=quiz_payload)
        assert q2.status_code == 200

        # Summative Final Exam caps score at max_score=4 with bonus=5 and enforces single_attempt.
        exam_resp = client.post(
            "/api/c/demo-course/quiz/final/submit",
            json={
                "student_name": "Élodie Martin",
                "answers": {"1": "A", "2": "B", "3": "C", "4": "C", "5": "A"},
            },
        )
        assert exam_resp.status_code == 200
        exam_data = exam_resp.json()
        assert exam_data["raw_points"] == 5.0
        assert exam_data["score"] == 4.0
        assert exam_data["total"] == 4.0
        assert exam_data["percentage"] == 100.0

        dup_resp = client.post(
            "/api/c/demo-course/quiz/final/submit",
            json={
                "student_name": "martin elodie",
                "answers": {"1": "A", "2": "B", "3": "C", "4": "C"},
            },
        )
        assert dup_resp.status_code == 409
