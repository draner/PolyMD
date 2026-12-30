"""End-to-end HTTP tests for Resources, Collection search API, and Assessments/Cohort Reports."""

from __future__ import annotations

import base64
from pathlib import Path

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


def _build_config(
    tmp_path: Path,
    courses: list[CourseEntry],
    *,
    default_language: str = "en",
) -> PolymdConfig:
    return PolymdConfig(
        platform=PlatformConfig(
            title="PolyMD Portal",
            subtitle="Teaching Hub",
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
        database_url=f"sqlite:///{(tmp_path / 'data' / 'resources.db').resolve().as_posix()}",
    )


def _write_minimal_course(tmp_path: Path, slug: str, *, language: str = "en") -> Path:
    course_dir = tmp_path / f"course_{slug}"
    (course_dir / "s1").mkdir(parents=True, exist_ok=True)
    (course_dir / "s1" / "lesson.md").write_text(
        "---\ntitle: Intro\n---\n\n# Intro\n\nMinimal lesson.\n",
        encoding="utf-8",
    )
    (course_dir / "course.yaml").write_text(
        'schema_version: "1"\n'
        f'title: "Minimal {slug}"\n'
        f"language: {language}\n"
        "sessions:\n"
        '  - id: "s1"\n'
        '    title: "Session One"\n'
        '    lesson: "s1/lesson.md"\n',
        encoding="utf-8",
    )
    return course_dir


def _write_resources_course(
    tmp_path: Path,
    slug: str,
    *,
    language: str = "en",
) -> Path:
    course_dir = tmp_path / f"course_{slug}"
    (course_dir / "s1").mkdir(parents=True, exist_ok=True)
    (course_dir / "resources" / "images").mkdir(parents=True, exist_ok=True)
    (course_dir / "s1" / "lesson.md").write_text(
        "---\ntitle: Intro\n---\n\n# Intro\n\nLesson body.\n",
        encoding="utf-8",
    )
    (course_dir / "resources" / "images" / "diagram.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>',
        encoding="utf-8",
    )
    (course_dir / "resources" / "cheatsheet.md").write_text(
        "---\n"
        'title: "CLI Cheatsheet"\n'
        'description: "Essential commands at a glance."\n'
        "---\n\n"
        "## Navigation\n\n"
        "Use `cd` and `ls` to explore.\n\n"
        "![Diagram](images/diagram.svg)\n",
        encoding="utf-8",
    )
    (course_dir / "course.yaml").write_text(
        'schema_version: "1"\n'
        f'title: "Resources Course {slug}"\n'
        f"language: {language}\n"
        "sessions:\n"
        '  - id: "s1"\n'
        '    title: "Session One"\n'
        '    lesson: "s1/lesson.md"\n'
        "resources:\n"
        "  pages:\n"
        '    - id: "cheatsheet"\n'
        '      title: "CLI Cheatsheet"\n'
        '      description: "Essential commands."\n'
        '      file: "resources/cheatsheet.md"\n',
        encoding="utf-8",
    )
    return course_dir


def test_unconfigured_resources_and_assessments_hidden_and_404(tmp_path: Path) -> None:
    course_dir = _write_minimal_course(tmp_path, "minimal")
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="minimal",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
            )
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        home = client.get("/c/minimal")
        assert home.status_code == 200
        assert "/c/minimal/resources" not in home.text
        assert "/c/minimal/assessments" not in home.text

        assert client.get("/c/minimal/resources").status_code == 404
        assert client.get("/c/minimal/assessments").status_code == 404


def test_resources_page_renders_reference_pages_and_base64_download(
    tmp_path: Path,
) -> None:
    course_dir = _write_resources_course(tmp_path, "res-pages")
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="res-pages",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
            )
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        home = client.get("/c/res-pages")
        assert home.status_code == 200
        assert "/c/res-pages/resources" in home.text
        assert "/c/res-pages/assessments" not in home.text

        page = client.get("/c/res-pages/resources")
        assert page.status_code == 200
        assert "CLI Cheatsheet" in page.text
        assert "Essential commands at a glance." in page.text
        assert "Use <code>cd</code> and <code>ls</code> to explore." in page.text
        assert "/c/res-pages/download/page/cheatsheet" in page.text
        assert "<main" in page.text
        assert "<nav" in page.text
        assert "skip-link" in page.text
        for cdn in ("cdn.tailwindcss.com", "cdn.jsdelivr.net", "unpkg.com", "fonts.googleapis.com"):
            assert cdn not in page.text

        dl = client.get("/c/res-pages/download/page/cheatsheet")
        assert dl.status_code == 200
        assert dl.headers["content-type"].startswith("text/markdown")
        assert "attachment;" in dl.headers.get("content-disposition", "")
        expected_svg_b64 = base64.b64encode(
            (course_dir / "resources" / "images" / "diagram.svg").read_bytes()
        ).decode("ascii")
        assert f"data:image/svg+xml;base64,{expected_svg_b64}" in dl.text

        assert client.get("/c/res-pages/download/page/unknown").status_code == 404


def test_resources_and_page_download_enforce_password_mode(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("RES_STUDENT_PW", "student-secret")
    course_dir = _write_resources_course(tmp_path, "locked-res")
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="locked-res",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
                access=CourseAccessConfig(mode="password", student_password_env="RES_STUDENT_PW"),
            )
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        res_unauth = client.get("/c/locked-res/resources", follow_redirects=False)
        assert res_unauth.status_code == 303
        assert res_unauth.headers["location"].startswith("/c/locked-res/login?next=")

        dl_unauth = client.get("/c/locked-res/download/page/cheatsheet", follow_redirects=False)
        assert dl_unauth.status_code == 303
        assert dl_unauth.headers["location"].startswith("/c/locked-res/login?next=")

        login = client.post(
            "/c/locked-res/login",
            data={"password": "student-secret"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        assert client.get("/c/locked-res/resources").status_code == 200
        assert client.get("/c/locked-res/download/page/cheatsheet").status_code == 200


def _write_collection_course(
    tmp_path: Path,
    slug: str,
    *,
    language: str = "en",
) -> Path:
    course_dir = tmp_path / f"course_{slug}"
    (course_dir / "s1").mkdir(parents=True, exist_ok=True)
    refs_dir = course_dir / "resources" / "references"
    (refs_dir / "images").mkdir(parents=True, exist_ok=True)
    (course_dir / "s1" / "lesson.md").write_text(
        "---\ntitle: Intro\n---\n\n# Intro\n\nLesson body.\n",
        encoding="utf-8",
    )
    (refs_dir / "README.md").write_text(
        "# References overview\n\nExcluded from items.\n",
        encoding="utf-8",
    )
    (refs_dir / "images" / "net.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"></svg>',
        encoding="utf-8",
    )
    (refs_dir / "cs101.md").write_text(
        "---\n"
        'id: "CS-101"\n'
        'title: "Architecture Réseau"\n'
        'category: "core"\n'
        "tags:\n"
        '  - "python"\n'
        '  - "network"\n'
        'summary: "Fondamentaux TCP/IP et sockets."\n'
        "metadata:\n"
        '  credits: "6 ECTS"\n'
        "---\n\n"
        "Detailed content about sockets and HTTP.\n\n"
        "![Net](images/net.svg)\n",
        encoding="utf-8",
    )
    (refs_dir / "sec201.md").write_text(
        "---\n"
        'id: "SEC-201"\n'
        'title: "Applied Cryptography"\n'
        'category: "security"\n'
        "tags:\n"
        '  - "tls"\n'
        '  - "python"\n'
        'summary: "TLS, HMAC, and key rotation."\n'
        "metadata:\n"
        '  credits: "4 ECTS"\n'
        "---\n\n"
        "Constant-time comparisons prevent timing leaks.\n",
        encoding="utf-8",
    )
    (course_dir / "secret.md").write_text("Outside collection.\n", encoding="utf-8")
    (course_dir / "course.yaml").write_text(
        'schema_version: "1"\n'
        f'title: "Collections Course {slug}"\n'
        f"language: {language}\n"
        "sessions:\n"
        '  - id: "s1"\n'
        '    title: "Session One"\n'
        '    lesson: "s1/lesson.md"\n'
        "resources:\n"
        "  collections:\n"
        '    - id: "references"\n'
        '      title: "Course References"\n'
        '      description: "Curated study guides."\n'
        '      dir: "resources/references"\n'
        '      category_label: "Domain"\n',
        encoding="utf-8",
    )
    return course_dir


def test_collection_explorer_and_search_api_filter_accent_folded(
    tmp_path: Path,
) -> None:
    course_dir = _write_collection_course(tmp_path, "coll-en")
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="coll-en",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
            )
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        page = client.get("/c/coll-en/resources")
        assert page.status_code == 200
        assert "Course References" in page.text
        assert "CS-101" in page.text
        assert "SEC-201" in page.text
        assert "/api/c/coll-en/collections/references/search" in page.text
        assert "/c/coll-en/download/collection/references/cs101.md" in page.text
        assert "README.md" not in page.text
        assert "aria-live=\"polite\"" in page.text

        all_res = client.get("/api/c/coll-en/collections/references/search")
        assert all_res.status_code == 200
        payload = all_res.json()
        assert payload["collection_id"] == "references"
        assert payload["count"] == 2
        assert payload["query"] == ""
        assert payload["category"] is None
        assert payload["tag"] is None
        assert {item["id"] for item in payload["items"]} == {"CS-101", "SEC-201"}

        # Accent-folded multi-token search across title + body
        q_res = client.get(
            "/api/c/coll-en/collections/references/search",
            params={"q": "reseau sockets"},
        )
        assert q_res.status_code == 200
        q_payload = q_res.json()
        assert q_payload["count"] == 1
        item = q_payload["items"][0]
        assert item["id"] == "CS-101"
        assert item["category"] == "core"
        assert item["tags"] == ["python", "network"]
        assert item["metadata"] == {"credits": "6 ECTS"}
        assert item["rel_path"] == "cs101.md"
        assert item["download_url"] == "/c/coll-en/download/collection/references/cs101.md"

        # Category + tag exact filters
        cat_res = client.get(
            "/api/c/coll-en/collections/references/search",
            params={"category": "security", "tag": "python"},
        )
        assert cat_res.status_code == 200
        assert cat_res.json()["count"] == 1
        assert cat_res.json()["items"][0]["id"] == "SEC-201"

        empty_res = client.get(
            "/api/c/coll-en/collections/references/search",
            params={"category": "security", "tag": "network"},
        )
        assert empty_res.status_code == 200
        assert empty_res.json()["count"] == 0

        assert (
            client.get("/api/c/coll-en/collections/missing/search").status_code == 404
        )


def test_collection_search_and_item_download_enforce_auth_and_confinement(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("COLL_STUDENT_PW", "coll-pass")
    course_dir = _write_collection_course(tmp_path, "coll-sec")
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="coll-sec",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
                access=CourseAccessConfig(
                    mode="password",
                    student_password_env="COLL_STUDENT_PW",
                ),
            )
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        unauth_api = client.get("/api/c/coll-sec/collections/references/search")
        assert unauth_api.status_code == 401

        unauth_dl = client.get(
            "/c/coll-sec/download/collection/references/cs101.md",
            follow_redirects=False,
        )
        assert unauth_dl.status_code == 303

        login = client.post(
            "/c/coll-sec/login",
            data={"password": "coll-pass"},
            follow_redirects=False,
        )
        assert login.status_code == 303

        ok_dl = client.get("/c/coll-sec/download/collection/references/cs101.md")
        assert ok_dl.status_code == 200
        assert ok_dl.headers["content-type"].startswith("text/markdown")
        assert "attachment;" in ok_dl.headers.get("content-disposition", "")
        expected_svg_b64 = base64.b64encode(
            (course_dir / "resources" / "references" / "images" / "net.svg").read_bytes()
        ).decode("ascii")
        assert f"data:image/svg+xml;base64,{expected_svg_b64}" in ok_dl.text

        # Traversal and out-of-collection paths rejected
        assert (
            client.get(
                "/c/coll-sec/download/collection/references/%2e%2e/%2e%2e/secret.md"
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/c/coll-sec/download/collection/references/README.md"
            ).status_code
            == 404
        )
        assert (
            client.get(
                "/c/coll-sec/download/collection/references/missing.md"
            ).status_code
            == 404
        )


def _write_assessments_course(
    tmp_path: Path,
    slug: str,
    *,
    language: str = "en",
    include_reports: bool = False,
    first_session_open: bool = False,
) -> Path:
    course_dir = tmp_path / f"course_{slug}"
    (course_dir / "s1").mkdir(parents=True, exist_ok=True)
    assess_dir = course_dir / "assessments"
    assess_dir.mkdir(parents=True, exist_ok=True)
    (course_dir / "s1" / "lesson.md").write_text(
        "---\ntitle: Intro\n---\n\n# Intro\n\nLesson body.\n",
        encoding="utf-8",
    )
    (assess_dir / "rubric.md").write_text(
        "---\ntitle: Project Rubric\n---\n\n## Criteria\n\nArchitecture accounts for 40%.\n",
        encoding="utf-8",
    )
    (assess_dir / "peer_review.md").write_text(
        "---\ntitle: Peer Review Guide\n---\n\n## Instructions\n\nReview two peer repos.\n",
        encoding="utf-8",
    )
    (assess_dir / "final_exam.md").write_text(
        "---\n"
        'title: "Final Certification Exam"\n'
        "single_attempt: true\n"
        "max_score: 20\n"
        "---\n\n"
        "#### Question 1: TLS\n"
        "**What does TLS provide?**\n"
        "- [ ] A) Encryption and integrity\n"
        "- [ ] B) DNS caching\n\n"
        "> **Answer: A**\n"
        "> *Explanation:* TLS encrypts and authenticates transport traffic.\n",
        encoding="utf-8",
    )

    reports_yaml = ""
    if include_reports:
        reports_dir = assess_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        (reports_dir / "README.md").write_text(
            "---\n"
            'cohort: "Promo 2026"\n'
            'date: "2026-12-20"\n'
            "max_score: 20\n"
            "criteria:\n"
            '  - key: "arch"\n'
            '    label: "Architecture"\n'
            "    max: 10\n"
            '  - key: "tests"\n'
            '    label: "Testing"\n'
            "    max: 10\n"
            'bonus_label: "Docs Bonus"\n'
            "bonus_max: 2\n"
            "checks:\n"
            '  - "CI green"\n'
            '  - "Zero secrets committed"\n'
            "---\n\n"
            "Cohort summary notes.\n\n"
            "<script>alert('summary-xss')</script>\n",
            encoding="utf-8",
        )
        (reports_dir / "report_alpha.md").write_text(
            "---\n"
            'id: "team-alpha"\n'
            'name: "Team Alpha"\n'
            'subtitle: "Distributed Cache"\n'
            "members:\n"
            '  - "Alice"\n'
            '  - "Bob"\n'
            "scores:\n"
            "  arch: 9\n"
            "  tests: 8\n"
            "bonus: 1\n"
            'level: "Distinction"\n'
            "---\n\n"
            "Strong architecture.\n\n"
            "<script>alert('alpha-xss')</script>\n"
            '<img src="x" onerror="alert(1)">\n'
            "[bad](javascript:alert(2))\n",
            encoding="utf-8",
        )
        (reports_dir / "report_beta.md").write_text(
            "---\n"
            'id: "team-beta"\n'
            'name: "Team Beta"\n'
            'subtitle: "Search Engine"\n'
            "members:\n"
            '  - "Charlie"\n'
            "scores:\n"
            "  arch: 9\n"
            "  tests: 9\n"
            "bonus: 0\n"
            'level: "Distinction"\n'
            "---\n\n"
            "Excellent test coverage.\n",
            encoding="utf-8",
        )
        (reports_dir / "report_gamma.md").write_text(
            "---\n"
            'id: "team-gamma"\n'
            'name: "Team Gamma"\n'
            'subtitle: "CLI Toolkit"\n'
            "members:\n"
            '  - "Dana"\n'
            "scores:\n"
            "  arch: 7\n"
            "  tests: 7\n"
            "bonus: 0\n"
            'level: "Pass"\n'
            "---\n\n"
            "Solid foundation.\n",
            encoding="utf-8",
        )
        reports_yaml = (
            "  reports:\n"
            '    dir: "assessments/reports"\n'
            '    title: "Cohort 2026 Evaluations"\n'
        )

    (course_dir / "course.yaml").write_text(
        'schema_version: "1"\n'
        f'title: "Assessments Course {slug}"\n'
        f"language: {language}\n"
        "defaults:\n"
        f"  first_session_open: {'true' if first_session_open else 'false'}\n"
        "  unlock_all: false\n"
        "sessions:\n"
        '  - id: "s1"\n'
        '    title: "Session One"\n'
        '    lesson: "s1/lesson.md"\n'
        "assessments:\n"
        '  rubric: "assessments/rubric.md"\n'
        '  peer_review: "assessments/peer_review.md"\n'
        '  final_exam: "assessments/final_exam.md"\n'
        f"{reports_yaml}",
        encoding="utf-8",
    )
    return course_dir


def test_assessments_page_renders_rubric_peer_review_and_final_exam_without_drip_gate(
    tmp_path: Path,
) -> None:
    course_dir = _write_assessments_course(
        tmp_path,
        "assess-en",
        language="en",
        first_session_open=False,
    )
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="assess-en",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
            )
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        home = client.get("/c/assess-en")
        assert home.status_code == 200
        assert "/c/assess-en/assessments" in home.text
        assert "/c/assess-en/resources" not in home.text

        page = client.get("/c/assess-en/assessments")
        assert page.status_code == 200
        assert "Architecture accounts for 40%." in page.text
        assert "Review two peer repos." in page.text
        # Interactive final exam form reused cleanly without drip gate
        assert "Final Certification Exam" in page.text
        assert 'action="/api/c/assess-en/quiz/final/submit"' in page.text
        assert "data-quiz-form" in page.text
        assert "data-quiz-session-id" not in page.text
        # Never leak answers or explanations before submit
        assert "TLS encrypts and authenticates transport traffic." not in page.text
        assert "Answer: A" not in page.text
        # Zero external CDNs
        for cdn in ("cdn.tailwindcss.com", "cdn.jsdelivr.net", "unpkg.com", "fonts.googleapis.com"):
            assert cdn not in page.text

        # Submit final exam works end-to-end
        submit = client.post(
            "/api/c/assess-en/quiz/final/submit",
            json={"student_name": "Ada Lovelace", "answers": {"1": "A"}},
        )
        assert submit.status_code == 200
        assert submit.json()["score"] == 1.0
        assert submit.json()["quiz_id"] == "final_exam"


def test_assessments_page_french_localization_and_password_mode(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("ASSESS_PW", "exam-pass")
    course_dir = _write_assessments_course(tmp_path, "assess-fr", language="fr")
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="assess-fr",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
                access=CourseAccessConfig(mode="password", student_password_env="ASSESS_PW"),
            )
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        unauth = client.get("/c/assess-fr/assessments", follow_redirects=False)
        assert unauth.status_code == 303
        assert unauth.headers["location"].startswith("/c/assess-fr/login?next=")

        client.post("/c/assess-fr/login", data={"password": "exam-pass"})
        page = client.get("/c/assess-fr/assessments")
        assert page.status_code == 200
        assert 'lang="fr"' in page.text
        assert "Évaluations" in page.text
        assert "Barème" in page.text
        assert "Évaluation par les pairs" in page.text


def test_assessments_cohort_report_dashboard_competition_ranking_and_sanitization(
    tmp_path: Path,
) -> None:
    course_dir = _write_assessments_course(
        tmp_path,
        "cohort-en",
        language="en",
        include_reports=True,
    )
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="cohort-en",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
            )
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        page = client.get("/c/cohort-en/assessments")
        assert page.status_code == 200
        html = page.text

        # Summary metadata, criteria, checks
        assert "Cohort 2026 Evaluations" in html
        assert "Promo 2026" in html
        assert "2026-12-20" in html
        assert "Architecture" in html
        assert "Testing" in html
        assert "CI green" in html
        assert "Zero secrets committed" in html
        assert "Cohort summary notes." in html

        # Competition ranking 1, 1, 3 (Alpha=18, Beta=18, Gamma=14)
        assert html.index("Team Alpha") < html.index("Team Gamma")
        assert html.index("Team Beta") < html.index("Team Gamma")
        assert "#1" in html
        assert "#3" in html
        assert "#2" not in html
        # Score bars rendered with accessible progressbar semantics
        assert 'role="progressbar"' in html
        assert 'aria-valuenow="18"' in html
        assert 'aria-valuenow="14"' in html
        assert "Distinction" in html
        assert "Pass" in html
        assert "Alice" in html
        assert "Bob" in html
        assert "/c/cohort-en/download/report/team-alpha" in html

        # XSS payloads stripped by sanitize_report_markdown before HTML rendering
        assert "<script>alert('summary-xss')</script>" not in html
        assert "<script>alert('alpha-xss')</script>" not in html
        assert "onerror=" not in html.lower()
        assert "javascript:alert" not in html.lower()


def test_cohort_report_download_sanitized_markdown_and_auth(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("RPT_STUDENT_PW", "rpt-pass")
    course_dir = _write_assessments_course(
        tmp_path,
        "cohort-sec",
        include_reports=True,
    )
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="cohort-sec",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
                access=CourseAccessConfig(mode="password", student_password_env="RPT_STUDENT_PW"),
            )
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        unauth = client.get(
            "/c/cohort-sec/download/report/team-alpha",
            follow_redirects=False,
        )
        assert unauth.status_code == 303

        client.post("/c/cohort-sec/login", data={"password": "rpt-pass"})

        dl = client.get("/c/cohort-sec/download/report/team-alpha")
        assert dl.status_code == 200
        assert dl.headers["content-type"].startswith("text/markdown")
        assert "attachment;" in dl.headers.get("content-disposition", "")
        assert "Strong architecture." in dl.text
        assert "<script>" not in dl.text.lower()
        assert "onerror=" not in dl.text.lower()
        assert "javascript:" not in dl.text.lower()

        assert client.get("/c/cohort-sec/download/report/nonexistent").status_code == 404
        assert (
            client.get("/c/cohort-sec/download/report/%2e%2e/secret").status_code == 403
        )


def test_assessments_migrated_shell_deep_links_and_sortable_cohort_reports(
    tmp_path: Path,
) -> None:
    import re

    course_dir = _write_assessments_course(
        tmp_path,
        "cohort-dl",
        language="en",
        include_reports=True,
    )
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="cohort-dl",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
            )
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        # Default view opens first tab (rubric) on Swiss Academic Studio shell
        default_resp = client.get("/c/cohort-dl/assessments")
        assert default_resp.status_code == 200
        default_html = default_resp.text
        assert "sas-topbar" in default_html
        assert "/static/css/components.css" in default_html
        assert "/static/js/assessments-ui.js" in default_html
        assert "polymd.css" not in default_html
        assert "tailwind.min.css" not in default_html
        assert "alpine.min.js" not in default_html
        assert "mermaid.min.js" not in default_html
        assert "katex.min.js" not in default_html
        assert 'data-active-view="rubric"' in default_html
        assert 'data-active-team="overview"' in default_html
        assert 'id="tab-assess-rubric"' in default_html
        assert re.search(
            r'id="tab-assess-rubric"[^>]*aria-selected="true"', default_html
        )

        # Redundant team overview card grid removed
        assert "studio-cohort-cards-grid" not in default_html
        assert "studio-team-overview-card" not in default_html
        assert "sas-cohort-cards-grid" not in default_html

        # Direct ?view=final_exam opens final exam tab immediately
        exam_html = client.get("/c/cohort-dl/assessments?view=final_exam").text
        assert 'data-active-view="final_exam"' in exam_html
        assert re.search(
            r'id="tab-assess-final_exam"[^>]*aria-selected="true"', exam_html
        )
        assert re.search(
            r'<section[^>]*id="panel-assess-final_exam"(?![^>]*\bhidden\b)',
            exam_html,
        )

        # Direct ?view=peer_review opens peer review tab immediately
        peer_html = client.get("/c/cohort-dl/assessments?view=peer_review").text
        assert 'data-active-view="peer_review"' in peer_html
        assert re.search(
            r'id="tab-assess-peer_review"[^>]*aria-selected="true"', peer_html
        )

        # Direct ?view=reports shows sortable leaderboard with aria-sort buttons & Open report links
        reports_html = client.get("/c/cohort-dl/assessments?view=reports").text
        assert 'data-active-view="reports"' in reports_html
        assert 'data-active-team="overview"' in reports_html
        assert "data-cohort-leaderboard" in reports_html
        assert "data-sort-status" in reports_html
        assert 'aria-sort="ascending"' in reports_html
        assert 'aria-sort="none"' in reports_html
        for col in ("rank", "name", "score", "bonus"):
            assert f'data-sort-col="{col}"' in reports_html
            assert f'data-sort-trigger="{col}"' in reports_html
        assert "Open report" in reports_html
        assert 'href="?view=reports&amp;team=team-alpha"' in reports_html

        # Direct ?view=reports&team=team-beta opens team-beta report pane with compact nav
        beta_html = client.get(
            "/c/cohort-dl/assessments?view=reports&team=team-beta"
        ).text
        assert 'data-active-view="reports"' in beta_html
        assert 'data-active-team="team-beta"' in beta_html
        assert re.search(
            r'<article[^>]*id="report-team-beta"(?![^>]*\bhidden\b)',
            beta_html,
        )
        assert "data-cohort-overview-btn" in beta_html
        assert "data-cohort-team-select" in beta_html
        assert "data-cohort-prev-btn" in beta_html
        assert "data-cohort-next-btn" in beta_html

        # Implicit ?team=team-gamma without ?view= opens reports tab & team-gamma pane
        gamma_html = client.get("/c/cohort-dl/assessments?team=team-gamma").text
        assert 'data-active-view="reports"' in gamma_html
        assert 'data-active-team="team-gamma"' in gamma_html
        assert re.search(
            r'<article[^>]*id="report-team-gamma"(?![^>]*\bhidden\b)',
            gamma_html,
        )
        # Last team (gamma) has Next button disabled
        gamma_slice = gamma_html[gamma_html.index('id="report-team-gamma"') :]
        assert re.search(r'data-cohort-next-btn[^>]*disabled', gamma_slice)
        # First team (alpha) has Previous button disabled
        alpha_slice = gamma_html[
            gamma_html.index('id="report-team-alpha"') : gamma_html.index(
                'id="report-team-beta"'
            )
        ]
        assert re.search(r'data-cohort-prev-btn[^>]*disabled', alpha_slice)

        # Invalid view and unknown team fall back safely
        bad_view = client.get("/c/cohort-dl/assessments?view=nonexistent").text
        assert 'data-active-view="rubric"' in bad_view
        assert 'data-active-team="overview"' in bad_view

        bad_team = client.get(
            "/c/cohort-dl/assessments?view=reports&team=missing-team"
        ).text
        assert 'data-active-view="reports"' in bad_team
        assert 'data-active-team="overview"' in bad_team


def test_assessments_conditional_rich_assets_detect_final_exam_math(
    tmp_path: Path,
) -> None:
    course_dir = _write_assessments_course(tmp_path, "assess-math", language="en")
    (course_dir / "assessments" / "final_exam.md").write_text(
        "---\n"
        'title: "Math Final Exam"\n'
        "single_attempt: true\n"
        "---\n\n"
        "#### Question 1: Calculus\n"
        "**Evaluate $\\int_0^1 x\\,dx$:**\n"
        "- [ ] A) $1/2$\n"
        "- [ ] B) $1$\n\n"
        "> **Answer: A**\n"
        "> *Explanation:* Power rule gives $x^2/2$.\n",
        encoding="utf-8",
    )
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="assess-math",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
            )
        ],
    )
    app = create_app(config, _dev_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        html = client.get("/c/assess-math/assessments?view=final_exam").text
        assert "katex.min.css" in html
        assert "katex.min.js" in html
        assert "mermaid.min.js" not in html
        assert "sas-quiz-progress" in html
        assert "polymd.css" not in html

