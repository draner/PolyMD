"""End-to-end validation and HTTP integration tests for examples/demo-course and polymd.yaml.example."""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from polymd.cli import app
from polymd.config import (
    CourseEntry,
    GitCourseSource,
    LocalCourseSource,
    PlatformConfig,
    PolymdConfig,
    PythonRuntimeConfig,
    RuntimeSettings,
    load_course_manifest,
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


def _extract_notebook_config(html: str) -> dict[str, Any]:
    match = re.search(
        r'<script\s+type="application/json"\s+data-notebook-config>(.*?)</script>',
        html,
        flags=re.DOTALL,
    )
    assert match is not None, "Missing <script type='application/json' data-notebook-config>"
    return json.loads(match.group(1))  # type: ignore[no-any-return]


def _assert_no_coop_coep(headers: Any) -> None:
    lower_headers = {k.lower() for k in headers}
    assert "cross-origin-opener-policy" not in lower_headers
    assert "cross-origin-embedder-policy" not in lower_headers


def _make_demo_app_inputs(
    tmp_path: Path,
    *,
    python_runtime: PythonRuntimeConfig | None = None,
) -> tuple[PolymdConfig, RuntimeSettings]:
    data_dir = tmp_path / "data"
    config = PolymdConfig(
        platform=PlatformConfig(
            title="PolyMD Demo Portal",
            subtitle="Showcase",
            default_language="en",
            data_dir=str(data_dir),
            sync_on_startup=False,
            python_runtime=python_runtime or PythonRuntimeConfig(),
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

    # Confirm platform.python_runtime opts into cdn mode with allow_pypi: true
    # and documents offline disabled and air-gapped local modes.
    rt = config.platform.python_runtime
    assert rt.mode == "cdn"
    assert rt.allow_pypi is True
    assert rt.cdn_url is not None and rt.cdn_url.endswith("/")
    assert 'mode: "disabled"' in raw_text
    assert 'mode: "local"' in raw_text
    assert "local_dir" in raw_text
    assert "wheels/" in raw_text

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


def test_demo_course_preserves_s1_s2_and_serves_s3_notebooks_in_all_modes(tmp_path: Path) -> None:
    manifest = load_course_manifest(DEMO_COURSE_DIR / "course.yaml")
    session_ids = [s.id for s in manifest.sessions]
    assert session_ids == ["s1", "s2", "s3"]

    # s1 and s2 remain classic Markdown/Marp sessions untouched.
    s1 = manifest.get_session("s1")
    s2 = manifest.get_session("s2")
    s3 = manifest.get_session("s3")
    assert s1 is not None and s1.lab == "labs/01_tooling_lab.md"
    assert s1.solution == "solutions/01_tooling_solution.md"
    assert s2 is not None and s2.solution == "solutions/02_quality_solution.md"
    assert s3 is not None
    assert s3.lab_notebook_path() == "labs/03_data_analysis.ipynb"
    assert s3.lab_markdown_path() == "labs/03_data_analysis_instructions.md"
    assert s3.solution_notebook_path() == "solutions/03_data_analysis_solution.ipynb"
    assert manifest.merged_lab_packages(s3) == ("numpy", "matplotlib", "tabulate")
    assert s3.lab_files() == ("labs/data/measurements.csv",)

    # 1. Default disabled mode: read-only, zero external CDNs, downloads & mounted CSV work.
    disabled_config, disabled_settings = _make_demo_app_inputs(tmp_path / "disabled")
    with TestClient(create_app(disabled_config, disabled_settings, run_startup_sync=False)) as client:
        for route in (
            "/c/demo-course/session/s3",
            "/c/demo-course/session/s3?tab=lab",
            "/c/demo-course/session/s3?tab=solution",
        ):
            resp = client.get(route)
            assert resp.status_code == 200, f"Route {route} returned {resp.status_code}"
            _assert_no_external_cdns(resp.text, route=route)
            _assert_no_coop_coep(resp.headers)

        lab_html = client.get("/c/demo-course/session/s3?tab=lab").text
        lab_cfg = _extract_notebook_config(lab_html)
        assert lab_cfg["mode"] == "disabled"
        assert lab_cfg["runtimeBaseUrl"] is None
        assert lab_cfg["workerUrl"] is None
        assert lab_cfg["allowPypi"] is False
        assert lab_cfg["packages"] == ["numpy", "matplotlib", "tabulate"]
        assert lab_cfg["files"] == [
            {
                "path": "labs/data/measurements.csv",
                "url": "/c/demo-course/session/s3/notebook/lab/files/labs/data/measurements.csv",
            }
        ]
        # Verify protected setup cell metadata is preserved.
        assert any(
            cell.get("cell_type") == "code"
            and cell.get("editable") is False
            and cell.get("deletable") is False
            for cell in lab_cfg["cells"]
        )

        # Conditional KaTeX loads for math in s3 Markdown cells.
        assert "vendor/katex/katex.min.js" in lab_html

        sol_html = client.get("/c/demo-course/session/s3?tab=solution").text
        sol_cfg = _extract_notebook_config(sol_html)
        assert sol_cfg["mode"] == "disabled"
        assert sol_cfg["runtimeBaseUrl"] is None
        assert sol_cfg["workerUrl"] is None
        assert sol_cfg["packages"] == ["numpy", "matplotlib", "tabulate"]
        assert sol_cfg["files"] == [
            {
                "path": "labs/data/measurements.csv",
                "url": "/c/demo-course/session/s3/notebook/solution/files/labs/data/measurements.csv",
            }
        ]

        # .ipynb downloads serve original nbformat v4 notebooks.
        lab_dl = client.get("/c/demo-course/download/session/s3/lab/notebook")
        assert lab_dl.status_code == 200
        assert lab_dl.headers["content-type"].startswith("application/x-ipynb+json")
        lab_ipynb = lab_dl.json()
        assert lab_ipynb["nbformat"] == 4

        sol_dl = client.get("/c/demo-course/download/session/s3/solution")
        assert sol_dl.status_code == 200
        assert sol_dl.headers["content-type"].startswith("application/x-ipynb+json")
        sol_ipynb = sol_dl.json()
        assert sol_ipynb["nbformat"] == 4

        # Mounted CSV dataset route serves text/csv cleanly.
        csv_resp = client.get(
            "/c/demo-course/session/s3/notebook/lab/files/labs/data/measurements.csv"
        )
        assert csv_resp.status_code == 200
        assert csv_resp.headers["content-type"].startswith("text/csv")
        assert "team,session,score,duration_min,tests_passed" in csv_resp.text
        assert "team-alpha" in csv_resp.text

        sol_csv_resp = client.get(
            "/c/demo-course/session/s3/notebook/solution/files/labs/data/measurements.csv"
        )
        assert sol_csv_resp.status_code == 200
        assert sol_csv_resp.headers["content-type"].startswith("text/csv")
        assert "team-alpha" in sol_csv_resp.text

        # Course Search indexes s3 Markdown cells and instructions, not code cell internals.
        md_search = client.get("/api/c/demo-course/search", params={"q": "measurements"})
        assert md_search.status_code == 200
        md_urls = [
            item["url"]
            for group in md_search.json()["groups"]
            for item in group["items"]
        ]
        assert "/c/demo-course/session/s3?tab=lab" in md_urls

        sol_search = client.get("/api/c/demo-course/search", params={"q": "reference walkthrough"})
        assert sol_search.status_code == 200
        sol_urls = [
            item["url"]
            for group in sol_search.json()["groups"]
            for item in group["items"]
        ]
        assert "/c/demo-course/session/s3?tab=solution" in sol_urls

        code_leak_search = client.get("/api/c/demo-course/search", params={"q": "load_cohort_rows"})
        assert code_leak_search.status_code == 200
        assert code_leak_search.json()["total"] == 0

        # Drip-locking s3 solution hides it from student Course Search.
        admin_login = client.post("/login", data={"password": "demo-admin-key"}, follow_redirects=False)
        assert admin_login.status_code == 303
        toggle = client.post(
            "/api/c/demo-course/admin/toggle",
            json={"session_id": "s3", "content_type": "solution", "is_visible": False},
        )
        assert toggle.status_code == 200
        client.cookies.clear()

        locked_search = client.get("/api/c/demo-course/search", params={"q": "reference walkthrough"})
        assert locked_search.status_code == 200
        locked_urls = [
            item["url"]
            for group in locked_search.json()["groups"]
            for item in group["items"]
        ]
        assert "/c/demo-course/session/s3?tab=solution" not in locked_urls

        locked_sol_csv = client.get(
            "/c/demo-course/session/s3/notebook/solution/files/labs/data/measurements.csv"
        )
        assert locked_sol_csv.status_code == 403

    # 2. Local mode: points to /runtime/pyodide/ and serves self-hosted assets.
    pyodide_dir = tmp_path / "pyodide"
    pyodide_dir.mkdir()
    (pyodide_dir / "pyodide.js").write_text("// stub\n", encoding="utf-8")
    local_config, local_settings = _make_demo_app_inputs(
        tmp_path / "local",
        python_runtime=PythonRuntimeConfig(
            mode="local",
            local_dir=str(pyodide_dir),
            resolved_local_dir=pyodide_dir.resolve(),
        ),
    )
    with TestClient(create_app(local_config, local_settings, run_startup_sync=False)) as client:
        resp = client.get("/c/demo-course/session/s3?tab=lab")
        assert resp.status_code == 200
        _assert_no_coop_coep(resp.headers)
        cfg = _extract_notebook_config(resp.text)
        assert cfg["mode"] == "local"
        assert cfg["runtimeBaseUrl"] == "/runtime/pyodide/"
        assert cfg["workerUrl"] == "/static/js/pyodide-worker.js"
        assert cfg["allowPypi"] is False
        assert client.get("/runtime/pyodide/pyodide.js").status_code == 200

    # 3. CDN mode (matching polymd.yaml.example): emits pinned CDN URL and allowPypi=true.
    cdn_config, cdn_settings = _make_demo_app_inputs(
        tmp_path / "cdn",
        python_runtime=PythonRuntimeConfig(mode="cdn", allow_pypi=True),
    )
    with TestClient(create_app(cdn_config, cdn_settings, run_startup_sync=False)) as client:
        resp = client.get("/c/demo-course/session/s3?tab=lab")
        assert resp.status_code == 200
        _assert_no_coop_coep(resp.headers)
        cfg = _extract_notebook_config(resp.text)
        assert cfg["mode"] == "cdn"
        assert cfg["runtimeBaseUrl"] is not None and cfg["runtimeBaseUrl"].endswith("/")
        assert cfg["workerUrl"] == "/static/js/pyodide-worker.js"
        assert cfg["allowPypi"] is True
