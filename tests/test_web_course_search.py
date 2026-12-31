"""End-to-end HTTP tests for drip-aware Course Search API (GET /api/c/{slug}/search)."""

from __future__ import annotations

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


def _make_settings(tmp_path: Path) -> RuntimeSettings:
    return RuntimeSettings(
        env="development",
        cookie_secure=False,
        auth_secret_key="test-secret-key-for-course-search-32-chars",
        polymd_admin_key="super-secret-admin",
        database_url=f"sqlite:///{(tmp_path / 'data' / 'search.db').resolve().as_posix()}",
    )


def _make_config(tmp_path: Path, courses: list[CourseEntry]) -> PolymdConfig:
    return PolymdConfig(
        platform=PlatformConfig(
            title="PolyMD Studio",
            default_language="en",
            data_dir=str(tmp_path / "data"),
            sync_on_startup=False,
        ),
        courses=courses,
    )


def _write_search_course(tmp_path: Path, slug: str, *, language: str = "en") -> Path:
    course_dir = tmp_path / f"course_{slug}"
    for sub in ("lessons", "labs", "solutions", "slides", "quizzes", "pages", "refs"):
        (course_dir / sub).mkdir(parents=True, exist_ok=True)

    # Session 1 (open by default for lesson/slides/lab/quiz, solution locked initially? No, first_session_open unlocks s1 configured items; we'll explicitly set matrix in tests!)
    (course_dir / "lessons" / "s1.md").write_text(
        "---\n"
        'title: "Architecture Réseau"\n'
        'summary: "Foundations of HTTP and sockets."\n'
        "---\n\n"
        "## Sockets Overview\n\n"
        "Detailed lesson about **TCP sockets** and `resilience` patterns. "
        "Marker: OPEN_LESSON_TOKEN.\n",
        encoding="utf-8",
    )
    (course_dir / "labs" / "s1.md").write_text(
        "---\n"
        'title: "Network Socket Lab"\n'
        "commands:\n"
        '  - label: "Run probe"\n'
        '    command: "python probe.py --port 8080"\n'
        "---\n\n"
        "Hands-on lab guide. Marker: OPEN_LAB_TOKEN.\n",
        encoding="utf-8",
    )
    (course_dir / "solutions" / "s1.md").write_text(
        "---\n"
        'title: "Session 1 Official Solution"\n'
        "---\n\n"
        "Secret solution explanation. Marker: LOCKED_SOLUTION_TOKEN.\n",
        encoding="utf-8",
    )
    (course_dir / "slides" / "s1.md").write_text(
        "---\n"
        "marp: true\n"
        'title: "Slides Deck Networking"\n'
        "---\n\n"
        "# Networking Slides\n\n"
        "<!-- SPEAKER_SECRET_NOTE_TOKEN -->\n",
        encoding="utf-8",
    )
    (course_dir / "slides" / "s1.html").write_text(
        "<html><head></head><body><section><h1>Networking Slides</h1>"
        '<div class="bespoke-marp-note">SPEAKER_SECRET_NOTE_TOKEN</div>'
        "</section></body></html>",
        encoding="utf-8",
    )
    (course_dir / "quizzes" / "s1.md").write_text(
        "---\n"
        'title: "Quiz Networking Check"\n'
        "---\n\n"
        "#### Question 1: Handshake\n"
        "**Which handshake starts TCP?**\n"
        "- [ ] A) Three-way handshake\n"
        "- [ ] B) Two-way ping\n\n"
        "> **Answer: A**\n"
        "> *Explanation:* QUIZ_EXPLANATION_SECRET_TOKEN.\n",
        encoding="utf-8",
    )

    # Session 2 (locked for students)
    (course_dir / "lessons" / "s2.md").write_text(
        "---\n"
        'title: "Distributed Consensus Secret"\n'
        "---\n\n"
        "Advanced Raft details. Marker: LOCKED_S2_LESSON_TOKEN.\n",
        encoding="utf-8",
    )
    (course_dir / "quizzes" / "s2.md").write_text(
        "---\n"
        'title: "Locked Quiz S2"\n'
        "---\n\n"
        "#### Question 1: Consensus\n"
        "**LOCKED_S2_QUIZ_TOKEN?**\n"
        "- [ ] A) Raft\n"
        "- [ ] B) FTP\n\n"
        "> **Answer: A**\n"
        "> *Explanation:* Secret.\n",
        encoding="utf-8",
    )

    # Resource page (always accessible to course viewers)
    (course_dir / "pages" / "glossary.md").write_text(
        "---\n"
        'title: "Glossary & Cheatsheet"\n'
        'description: "Essential commands and definitions."\n'
        "---\n\n"
        "Reference guide with <strong>HTML</strong> about sockets. Marker: RESOURCE_PAGE_TOKEN.\n",
        encoding="utf-8",
    )

    # Collection item (always accessible to course viewers)
    (course_dir / "refs" / "tcp.md").write_text(
        "---\n"
        'id: "REF-TCP"\n'
        'title: "Protocole Réseau TCP"\n'
        'category: "Network"\n'
        "tags:\n"
        '  - "sockets"\n'
        'summary: "Guide pratique pour sockets TCP."\n'
        "---\n\n"
        "Full reference notes for TCP resilience. Marker: COLLECTION_ITEM_TOKEN.\n",
        encoding="utf-8",
    )

    (course_dir / "course.yaml").write_text(
        f"""schema_version: "1"
title: "Search Test Course"
code: "SRC-101"
language: "{language}"
defaults:
  first_session_open: false
  unlock_all: false
sessions:
  - id: "s1"
    title: "Foundations"
    subtitle: "HTTP & Sockets"
    lesson: "lessons/s1.md"
    lab: "labs/s1.md"
    solution: "solutions/s1.md"
    slides:
      source: "slides/s1.md"
      html: "slides/s1.html"
    quiz: "quizzes/s1.md"
  - id: "s2"
    title: "Consensus Systems"
    subtitle: "Raft & Paxos"
    lesson: "lessons/s2.md"
    quiz: "quizzes/s2.md"
resources:
  pages:
    - id: "glossary"
      title: "Glossary Page"
      description: "Quick definitions."
      file: "pages/glossary.md"
  collections:
    - id: "refs"
      title: "Reference Cards"
      description: "Searchable cards."
      dir: "refs"
""",
        encoding="utf-8",
    )
    return course_dir


def _flatten_items(payload: dict) -> list[dict]:
    items: list[dict] = []
    for group in payload.get("groups", []):
        items.extend(group.get("items", []))
    return items


def test_course_search_empty_short_and_unknown_course(tmp_path: Path) -> None:
    course_dir = _write_search_course(tmp_path, "src-basic")
    config = _make_config(
        tmp_path,
        [CourseEntry(slug="src-basic", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        assert client.get("/api/c/missing/search", params={"q": "tcp"}).status_code == 404

        empty = client.get("/api/c/src-basic/search", params={"q": "   "})
        assert empty.status_code == 200
        assert empty.json() == {"query": "", "too_short": False, "total": 0, "groups": []}

        short = client.get("/api/c/src-basic/search", params={"q": "a"})
        assert short.status_code == 200
        assert short.json() == {"query": "a", "too_short": True, "total": 0, "groups": []}


def test_course_search_enforces_access_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SRC_STUD_PW", "student-pass")
    course_dir = _write_search_course(tmp_path, "src-auth")
    config = _make_config(
        tmp_path,
        [
            CourseEntry(
                slug="src-auth",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
                access=CourseAccessConfig(mode="password", student_password_env="SRC_STUD_PW"),
            )
        ],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        unauth = client.get("/api/c/src-auth/search", params={"q": "RESOURCE_PAGE_TOKEN"})
        assert unauth.status_code == 401

        login = client.post("/c/src-auth/login", data={"password": "student-pass"}, follow_redirects=False)
        assert login.status_code == 303

        authed = client.get("/api/c/src-auth/search", params={"q": "RESOURCE_PAGE_TOKEN"})
        assert authed.status_code == 200
        assert authed.json()["total"] == 1


def test_course_search_drip_leak_prevention_and_deep_links(tmp_path: Path) -> None:
    course_dir = _write_search_course(tmp_path, "src-drip")
    config = _make_config(
        tmp_path,
        [CourseEntry(slug="src-drip", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        # Unlock ONLY s1 lesson, lab, slides; keep s1 solution, s1 quiz, and all of s2 locked.
        repo = app.state.polymd.drip_repo
        repo.set_visibility("src-drip", "s1", "lesson", True)
        repo.set_visibility("src-drip", "s1", "lab", True)
        repo.set_visibility("src-drip", "s1", "slides", True)
        repo.set_visibility("src-drip", "s1", "solution", False)
        repo.set_visibility("src-drip", "s1", "quiz", False)
        repo.set_visibility("src-drip", "s2", "lesson", False)
        repo.set_visibility("src-drip", "s2", "quiz", False)

        # Locked content must NEVER leak to students.
        for secret in (
            "LOCKED_SOLUTION_TOKEN",
            "LOCKED_S2_LESSON_TOKEN",
            "Distributed Consensus Secret",
            "Locked Quiz S2",
            "LOCKED_S2_QUIZ_TOKEN",
            "Quiz Networking Check",
            "SPEAKER_SECRET_NOTE_TOKEN",
            "QUIZ_EXPLANATION_SECRET_TOKEN",
        ):
            resp = client.get("/api/c/src-drip/search", params={"q": secret})
            assert resp.status_code == 200
            assert resp.json()["total"] == 0, f"Student leak detected for query {secret!r}"

        # Accent-folded multi-token query matches unlocked lesson + collection item.
        folded = client.get("/api/c/src-drip/search", params={"q": "reseau sockets"})
        assert folded.status_code == 200
        data = folded.json()
        group_keys = [g["key"] for g in data["groups"]]
        assert "sessions" in group_keys
        assert "collections" in group_keys
        items = _flatten_items(data)
        urls = {item["url"] for item in items}
        assert "/c/src-drip/session/s1?tab=lesson" in urls
        assert "/c/src-drip/resources?tab=coll-refs&item=REF-TCP" in urls

        # Resource page always accessible & excerpt is plain text (no raw HTML tags).
        page_res = client.get("/api/c/src-drip/search", params={"q": "RESOURCE_PAGE_TOKEN"})
        assert page_res.status_code == 200
        page_items = _flatten_items(page_res.json())
        assert len(page_items) == 1
        assert page_items[0]["url"] == "/c/src-drip/resources?tab=page-glossary"
        assert "<strong>" not in page_items[0]["excerpt"]
        assert "HTML" in page_items[0]["excerpt"]

        # Unlocked lab and slides title match with deep-linked URLs.
        lab_res = client.get("/api/c/src-drip/search", params={"q": "OPEN_LAB_TOKEN"})
        assert lab_res.status_code == 200
        assert _flatten_items(lab_res.json())[0]["url"] == "/c/src-drip/session/s1?tab=lab"

        slides_res = client.get("/api/c/src-drip/search", params={"q": "Slides Deck Networking"})
        assert slides_res.status_code == 200
        slides_items = _flatten_items(slides_res.json())
        assert len(slides_items) == 1
        assert slides_items[0]["url"] == "/c/src-drip/session/s1?tab=slides"
        assert slides_items[0]["type"] == "slides"

        # Unlocking s1 quiz exposes title, NEVER explanation or answer.
        repo.set_visibility("src-drip", "s1", "quiz", True)
        quiz_title_res = client.get("/api/c/src-drip/search", params={"q": "Quiz Networking Check"})
        assert quiz_title_res.status_code == 200
        assert _flatten_items(quiz_title_res.json())[0]["url"] == "/c/src-drip/session/s1?tab=quiz"
        quiz_secret_res = client.get("/api/c/src-drip/search", params={"q": "QUIZ_EXPLANATION_SECRET_TOKEN"})
        assert quiz_secret_res.status_code == 200
        assert quiz_secret_res.json()["total"] == 0


@pytest.mark.parametrize("role", ["demo", "teacher", "super-admin"])
def test_course_search_privileged_roles_bypass_drip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    role: str,
) -> None:
    monkeypatch.setenv("ROLE_STUD_PW", "stud-pw")
    monkeypatch.setenv("ROLE_DEMO_PW", "demo-pw")
    monkeypatch.setenv("ROLE_TEACH_PW", "teach-pw")
    course_dir = _write_search_course(tmp_path, f"src-{role}")
    config = _make_config(
        tmp_path,
        [
            CourseEntry(
                slug=f"src-{role}",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
                access=CourseAccessConfig(
                    mode="password",
                    student_password_env="ROLE_STUD_PW",
                    demo_password_env="ROLE_DEMO_PW",
                    teacher_password_env="ROLE_TEACH_PW",
                ),
            )
        ],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        if role == "super-admin":
            client.post("/login", data={"password": "super-secret-admin"})
        elif role == "teacher":
            client.post(f"/c/src-{role}/login", data={"password": "teach-pw"})
        else:
            client.post(f"/c/src-{role}/login", data={"password": "demo-pw"})

        for query, expected_url in (
            ("LOCKED_SOLUTION_TOKEN", f"/c/src-{role}/session/s1?tab=solution"),
            ("LOCKED_S2_LESSON_TOKEN", f"/c/src-{role}/session/s2?tab=lesson"),
            ("Locked Quiz S2", f"/c/src-{role}/session/s2?tab=quiz"),
        ):
            resp = client.get(f"/api/c/src-{role}/search", params={"q": query})
            assert resp.status_code == 200
            items = _flatten_items(resp.json())
            assert any(item["url"] == expected_url for item in items), (
                f"Expected {expected_url} for role={role} query={query}"
            )

        # Even privileged roles do not match speaker notes or quiz explanations in search index.
        assert client.get(f"/api/c/src-{role}/search", params={"q": "SPEAKER_SECRET_NOTE_TOKEN"}).json()["total"] == 0
        assert client.get(f"/api/c/src-{role}/search", params={"q": "QUIZ_EXPLANATION_SECRET_TOKEN"}).json()["total"] == 0


def test_course_search_palette_wired_into_migrated_course_shell_only(tmp_path: Path) -> None:
    course_dir = _write_search_course(tmp_path, "src-shell")
    config = _make_config(
        tmp_path,
        [CourseEntry(slug="src-shell", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        # Platform pages (no course_slug) must NOT include course search modal.
        catalog_html = client.get("/").text
        assert "data-course-search-trigger" not in catalog_html
        assert "data-course-search-modal" not in catalog_html

        login_html = client.get("/login").text
        assert "data-course-search-trigger" not in login_html
        assert "data-course-search-modal" not in login_html

        # Migrated Course pages automatically include search trigger & Ctrl+K dialog.
        for path in ("/c/src-shell", "/c/src-shell/resources"):
            html = client.get(path).text
            assert "data-course-search-trigger" in html
            assert "data-course-search-modal" in html
            assert 'role="dialog"' in html
            assert 'aria-modal="true"' in html
            assert 'data-search-url="/api/c/src-shell/search"' in html
            assert "/static/js/course-search.js" in html
            assert "Ctrl+K" in html
            assert "<script>" not in html


def test_resources_deep_link_state_mobile_back_and_conditional_rich_assets(tmp_path: Path) -> None:
    course_dir = _write_search_course(tmp_path, "src-res")
    # Add a second collection item containing a Mermaid diagram and KaTeX math.
    (course_dir / "refs" / "zz_math.md").write_text(
        "---\n"
        'id: "REF-MATH"\n'
        'title: "Queueing Theory"\n'
        'category: "Math"\n'
        "tags:\n"
        '  - "latency"\n'
        'summary: "Little law summary."\n'
        "---\n\n"
        "Formula: $L = \\lambda W$\n\n"
        "```mermaid\nflowchart LR\n  A --> B\n```\n",
        encoding="utf-8",
    )
    config = _make_config(
        tmp_path,
        [CourseEntry(slug="src-res", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        # Deep-link straight to collection tab + second item (REF-MATH).
        resp = client.get("/c/src-res/resources", params={"tab": "coll-refs", "item": "REF-MATH"})
        assert resp.status_code == 200
        html = resp.text

        # Swiss Academic Studio shell (no legacy CSS/Tailwind/Alpine).
        assert "sas-topbar" in html
        assert "polymd.css" not in html
        assert "tailwind.min.css" not in html
        assert "alpine.min.js" not in html
        assert "/static/js/resources-explorer.js" in html
        assert "/static/js/course-search.js" in html
        assert "data-resources-explorer" in html
        assert "data-collection-back" in html
        assert "Back to list" in html

        # Conditional KaTeX & Mermaid loaded because a non-first collection item needs them.
        assert "katex.min.js" in html
        assert "mermaid.min.js" in html

        # Deep-link selected tab & item rendered directly on the server.
        assert 'id="tab-res-coll-refs"' in html
        assert 'aria-selected="true"' in html
        assert 'data-mobile-pane="detail"' in html
        assert 'data-preview-title>Queueing Theory<' in html

        # Invalid tab / item fall back cleanly to first tab and first item.
        fallback = client.get("/c/src-res/resources", params={"tab": "unknown", "item": "MISSING"})
        assert fallback.status_code == 200
        fb_html = fallback.text
        assert 'id="tab-res-page-glossary"' in fb_html
        assert 'data-mobile-pane="master"' in fb_html


def test_balance_group_results_prevents_collection_starvation() -> None:
    from polymd.web.routes.search import _balance_group_results

    sessions = [{"title": f"S{i}"} for i in range(15)]
    resources = [{"title": f"R{i}"} for i in range(15)]
    collections = [{"title": f"C{i}"} for i in range(15)]

    balanced = _balance_group_results(
        [
            ("sessions", "Sessions", sessions),
            ("resources", "Resources", resources),
            ("collections", "Collections", collections),
        ],
        max_total=30,
    )
    by_key = {group["key"]: len(group["items"]) for group in balanced}
    assert sum(by_key.values()) == 30
    assert by_key["sessions"] == 10
    assert by_key["resources"] == 10
    assert by_key["collections"] == 10

    # Unused slots from a smaller group flow to remaining groups.
    uneven = _balance_group_results(
        [
            ("sessions", "Sessions", sessions),
            ("resources", "Resources", resources[:2]),
            ("collections", "Collections", collections),
        ],
        max_total=30,
    )
    uneven_by_key = {group["key"]: len(group["items"]) for group in uneven}
    assert sum(uneven_by_key.values()) == 30
    assert uneven_by_key["resources"] == 2
    assert uneven_by_key["sessions"] == 14
    assert uneven_by_key["collections"] == 14


def _write_notebook_file(path: Path, cells: list[dict[str, object]]) -> None:
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {
                "name": "python3",
                "display_name": "Python 3",
                "language": "python",
            }
        },
        "cells": cells,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _write_notebook_search_course(tmp_path: Path, slug: str) -> Path:
    course_dir = tmp_path / f"nb_course_{slug}"
    course_dir.mkdir(parents=True, exist_ok=True)

    # Session 1: standalone notebook lab + notebook solution
    _write_notebook_file(
        course_dir / "labs" / "s1.ipynb",
        [
            {
                "id": "s1-md-1",
                "cell_type": "markdown",
                "metadata": {},
                "source": (
                    "# Analyse Vectorielle\n\n"
                    "Explore **NumPy arrays** and broadcasting. Marker: OPEN_NB_LAB_TOKEN.\n\n"
                    "![diagram](data:image/png;base64,MD_BASE64_BLOB_TOKEN_AAAA)\n"
                ),
            },
            {
                "id": "s1-code-1",
                "cell_type": "code",
                "execution_count": 1,
                "metadata": {},
                "source": "CODE_CELL_SOURCE_SECRET_TOKEN = 42\nprint('CODE_OUTPUT_SECRET_TOKEN')",
                "outputs": [
                    {
                        "output_type": "stream",
                        "name": "stdout",
                        "text": ["CODE_OUTPUT_SECRET_TOKEN\n"],
                    },
                    {
                        "output_type": "display_data",
                        "data": {
                            "text/plain": ["PLAIN_OUTPUT_SECRET_TOKEN"],
                            "text/html": ["<p>HTML_OUTPUT_SECRET_TOKEN</p>"],
                            "image/png": "OUTPUT_BASE64_BLOB_SECRET_TOKEN_ZZZZ",
                        },
                    },
                ],
            },
            {
                "id": "s1-raw-1",
                "cell_type": "raw",
                "metadata": {},
                "source": "RAW_CELL_SECRET_TOKEN",
            },
        ],
    )
    _write_notebook_file(
        course_dir / "solutions" / "s1.ipynb",
        [
            {
                "id": "s1-sol-md",
                "cell_type": "markdown",
                "metadata": {},
                "source": (
                    "# Vectorized Solution\n\n"
                    "Reference notebook solution. Marker: LOCKED_NB_SOLUTION_TOKEN.\n"
                ),
            },
            {
                "id": "s1-sol-code",
                "cell_type": "code",
                "execution_count": 1,
                "metadata": {},
                "source": "print('SOL_OUTPUT_SECRET_TOKEN')",
                "outputs": [
                    {
                        "output_type": "stream",
                        "name": "stdout",
                        "text": ["SOL_OUTPUT_SECRET_TOKEN\n"],
                    }
                ],
            },
        ],
    )

    # Session 2: extended object lab (notebook + instructions.md) — locked for students
    _write_notebook_file(
        course_dir / "labs" / "s2.ipynb",
        [
            {
                "id": "s2-md-1",
                "cell_type": "markdown",
                "metadata": {},
                "source": "# Regression Lab\n\nLinear regression walkthrough. Marker: S2_NB_LAB_TOKEN.\n",
            },
            {
                "id": "s2-code-1",
                "cell_type": "code",
                "execution_count": 1,
                "metadata": {},
                "source": "print('S2_OUTPUT_SECRET_TOKEN')",
                "outputs": [
                    {
                        "output_type": "stream",
                        "name": "stdout",
                        "text": ["S2_OUTPUT_SECRET_TOKEN\n"],
                    }
                ],
            },
        ],
    )
    (course_dir / "labs" / "s2_instructions.md").write_text(
        "---\n"
        'title: "Regression Starter Guide"\n'
        "commands:\n"
        '  - label: "Inspect CSV"\n'
        '    command: "python inspect_csv.py"\n'
        "---\n\n"
        "Read the dataset notes carefully. Marker: S2_INSTRUCTIONS_TOKEN.\n",
        encoding="utf-8",
    )

    (course_dir / "course.yaml").write_text(
        """schema_version: "1"
title: "Notebook Search Course"
code: "NBS-101"
language: "en"
defaults:
  first_session_open: false
  unlock_all: false
sessions:
  - id: "s1"
    title: "Vectors"
    subtitle: "NumPy basics"
    lab: "labs/s1.ipynb"
    solution: "solutions/s1.ipynb"
  - id: "s2"
    title: "Modeling"
    subtitle: "Linear models"
    lab:
      notebook: "labs/s2.ipynb"
      instructions: "labs/s2_instructions.md"
""",
        encoding="utf-8",
    )
    return course_dir


def test_course_search_indexes_notebook_markdown_excludes_outputs_and_base64(
    tmp_path: Path,
) -> None:
    course_dir = _write_notebook_search_course(tmp_path, "nb-search")
    config = _make_config(
        tmp_path,
        [
            CourseEntry(
                slug="nb-search",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
            )
        ],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        repo = app.state.polymd.drip_repo
        repo.set_visibility("nb-search", "s1", "lab", True)
        repo.set_visibility("nb-search", "s1", "solution", False)
        repo.set_visibility("nb-search", "s2", "lab", False)

        # Matches heading and prose inside unlocked notebook Markdown cell (accent-folded)
        for query in ("Analyse Vectorielle", "OPEN_NB_LAB_TOKEN", "numpy broadcasting"):
            resp = client.get("/api/c/nb-search/search", params={"q": query})
            assert resp.status_code == 200
            items = _flatten_items(resp.json())
            assert len(items) == 1, f"Expected 1 hit for {query!r}, got {items}"
            assert items[0]["type"] == "lab"
            assert items[0]["url"] == "/c/nb-search/session/s1?tab=lab"
            assert "data:image" not in items[0]["excerpt"]
            assert "MD_BASE64_BLOB_TOKEN_AAAA" not in items[0]["excerpt"]

        # Code outputs, raw cells, and Base64 blobs are excluded from the index
        for excluded in (
            "CODE_OUTPUT_SECRET_TOKEN",
            "PLAIN_OUTPUT_SECRET_TOKEN",
            "HTML_OUTPUT_SECRET_TOKEN",
            "OUTPUT_BASE64_BLOB_SECRET_TOKEN_ZZZZ",
            "MD_BASE64_BLOB_TOKEN_AAAA",
            "RAW_CELL_SECRET_TOKEN",
            "CODE_CELL_SOURCE_SECRET_TOKEN",
        ):
            resp = client.get("/api/c/nb-search/search", params={"q": excluded})
            assert resp.status_code == 200
            assert resp.json()["total"] == 0, f"Excluded token leaked: {excluded!r}"

        # Locked solution notebook and locked s2 lab notebook (and instructions) never leak to students
        for locked in (
            "LOCKED_NB_SOLUTION_TOKEN",
            "Vectorized Solution",
            "S2_NB_LAB_TOKEN",
            "S2_INSTRUCTIONS_TOKEN",
            "inspect_csv.py",
        ):
            resp = client.get("/api/c/nb-search/search", params={"q": locked})
            assert resp.status_code == 200
            assert resp.json()["total"] == 0, f"Locked notebook leaked to student: {locked!r}"

        # Once s2 lab is unlocked, both notebook Markdown cell AND instructions.md match the single tab=lab entry
        repo.set_visibility("nb-search", "s2", "lab", True)
        for query in ("S2_NB_LAB_TOKEN", "S2_INSTRUCTIONS_TOKEN", "inspect_csv.py"):
            resp = client.get("/api/c/nb-search/search", params={"q": query})
            assert resp.status_code == 200
            items = _flatten_items(resp.json())
            assert len(items) == 1
            assert items[0]["url"] == "/c/nb-search/session/s2?tab=lab"
        # s2 code output remains excluded
        assert client.get("/api/c/nb-search/search", params={"q": "S2_OUTPUT_SECRET_TOKEN"}).json()["total"] == 0


@pytest.mark.parametrize("role", ["demo", "teacher", "super-admin"])
def test_course_search_privileged_roles_bypass_drip_for_notebooks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    role: str,
) -> None:
    monkeypatch.setenv("NB_STUD_PW", "stud-pw")
    monkeypatch.setenv("NB_DEMO_PW", "demo-pw")
    monkeypatch.setenv("NB_TEACH_PW", "teach-pw")
    slug = f"nb-{role}"
    course_dir = _write_notebook_search_course(tmp_path, slug)
    config = _make_config(
        tmp_path,
        [
            CourseEntry(
                slug=slug,
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
                access=CourseAccessConfig(
                    mode="password",
                    student_password_env="NB_STUD_PW",
                    demo_password_env="NB_DEMO_PW",
                    teacher_password_env="NB_TEACH_PW",
                ),
            )
        ],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        # Unauthenticated password course returns 401
        assert client.get(f"/api/c/{slug}/search", params={"q": "OPEN_NB_LAB_TOKEN"}).status_code == 401

        if role == "super-admin":
            client.post("/login", data={"password": "super-secret-admin"})
        elif role == "teacher":
            client.post(f"/c/{slug}/login", data={"password": "teach-pw"})
        else:
            client.post(f"/c/{slug}/login", data={"password": "demo-pw"})

        for query, expected_url in (
            ("LOCKED_NB_SOLUTION_TOKEN", f"/c/{slug}/session/s1?tab=solution"),
            ("S2_NB_LAB_TOKEN", f"/c/{slug}/session/s2?tab=lab"),
            ("S2_INSTRUCTIONS_TOKEN", f"/c/{slug}/session/s2?tab=lab"),
        ):
            resp = client.get(f"/api/c/{slug}/search", params={"q": query})
            assert resp.status_code == 200
            items = _flatten_items(resp.json())
            assert any(item["url"] == expected_url for item in items)

        # Even privileged roles do not get code outputs or Base64 blobs
        assert client.get(f"/api/c/{slug}/search", params={"q": "SOL_OUTPUT_SECRET_TOKEN"}).json()["total"] == 0
        assert client.get(f"/api/c/{slug}/search", params={"q": "OUTPUT_BASE64_BLOB_SECRET_TOKEN_ZZZZ"}).json()["total"] == 0

