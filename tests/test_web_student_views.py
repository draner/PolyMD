"""End-to-end HTTP tests for Polytechnique Studio student views and Course Layout presets (#40)."""

from __future__ import annotations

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


def _make_settings(tmp_path: Path) -> RuntimeSettings:
    return RuntimeSettings(
        env="development",
        auth_secret_key="test-secret-key-for-student-views-32-chars",
        polymd_admin_key="super-secret-admin",
        database_url=f"sqlite:///{(tmp_path / 'polymd.db').as_posix()}",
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


def _write_studio_course(
    tmp_path: Path,
    slug: str,
    *,
    language: str = "en",
    layout_yaml: str = "",
    include_resources: bool = False,
    include_assessments: bool = False,
) -> Path:
    course_dir = tmp_path / "courses" / slug
    for sub in ("lessons", "slides", "labs", "quizzes", "solutions", "docs", "refs", "reports"):
        (course_dir / sub).mkdir(parents=True, exist_ok=True)

    (course_dir / "lessons" / "s1.md").write_text(
        """---
type: lesson
title: "Foundations"
duration: "2h"
---

## Architecture

System overview body.

## Security

Confinement details.
""",
        encoding="utf-8",
    )
    (course_dir / "slides" / "s1.html").write_text(
        "<html><head></head><body><h1>Slide 1</h1></body></html>",
        encoding="utf-8",
    )
    (course_dir / "labs" / "s1.md").write_text(
        """---
type: lab
title: "Setup Lab"
commands:
  - label: "Run tests"
    command: "uv run pytest"
  - label: "Run linter"
    command: "uv run ruff check src"
---

## Steps

Follow instructions.
""",
        encoding="utf-8",
    )
    (course_dir / "quizzes" / "s1.md").write_text(
        """---
type: quiz
title: "Session 1 Check"
---

### Question 1
What is 2 + 2?
- A) 4
- B) 5
Answer: A
Explanation: Basic arithmetic.
""",
        encoding="utf-8",
    )
    (course_dir / "solutions" / "s1.md").write_text(
        """---
type: solution
title: "Session 1 Solution"
---

## Official Answer

SOLUTION_MARKER_40_XYZ
""",
        encoding="utf-8",
    )
    (course_dir / "lessons" / "s2.md").write_text(
        "## Advanced\n\nLOCKED_S2_MARKER\n",
        encoding="utf-8",
    )

    extra_sections = ""
    if include_resources:
        (course_dir / "docs" / "cheatsheet.md").write_text(
            "---\ntype: page\ntitle: \"Cheatsheet\"\n---\n\n## Commands\n\nEssential CLI.\n",
            encoding="utf-8",
        )
        (course_dir / "refs" / "alpha.md").write_text(
            """---
type: collection
id: "REF-01"
title: "Réseau et Sockets"
category: "Network"
tags:
  - python
  - async
summary: "Guide réseau pour microservices Python."
metadata:
  credits: "4 ECTS"
---

Detailed guide covering sockets, réseau resilience, and async I/O.
""",
            encoding="utf-8",
        )
        (course_dir / "refs" / "beta.md").write_text(
            """---
type: collection
id: "REF-02"
title: "Sécurité Applicative"
category: "Security"
tags:
  - python
summary: "Bonnes pratiques de confinement."
metadata:
  credits: "3 ECTS"
---

Security patterns for offline web apps.
""",
            encoding="utf-8",
        )
        extra_sections += """
resources:
  pages:
    - id: "cheatsheet"
      title: "Quick Cheatsheet"
      description: "Daily shortcuts."
      file: "docs/cheatsheet.md"
  collections:
    - id: "library"
      title: "Reference Library"
      description: "Searchable domain notes."
      dir: "refs"
      category_label: "Track"
"""

    if include_assessments:
        (course_dir / "docs" / "rubric.md").write_text(
            "---\ntype: page\ntitle: \"Grading Rubric\"\n---\n\n## Criteria\n\nQuality 100%.\n",
            encoding="utf-8",
        )
        (course_dir / "docs" / "peer.md").write_text(
            "---\ntype: page\ntitle: \"Peer Review\"\n---\n\n## Protocol\n\nAudit PRs.\n",
            encoding="utf-8",
        )
        (course_dir / "quizzes" / "final.md").write_text(
            """---
type: quiz
title: "Final Exam"
single_attempt: true
---

### Question 1
Which protocol encrypts HTTP?
- A) TLS
- B) FTP
Answer: A
Explanation: TLS provides transport encryption.
""",
            encoding="utf-8",
        )
        (course_dir / "reports" / "README.md").write_text(
            """---
cohort: "Promo 2026"
date: "2026-12-20"
max_score: 20
criteria:
  - key: "arch"
    label: "Architecture"
    max_score: 10
  - key: "tests"
    label: "Testing"
    max_score: 10
checks:
  - "CI green"
---

Cohort summary overview.
""",
            encoding="utf-8",
        )
        (course_dir / "reports" / "report_01_alpha.md").write_text(
            """---
id: "team-alpha"
name: "Team Alpha"
subtitle: "Multi-agent supervisor"
members:
  - "Alice Martin"
  - "Bob Leroy"
scores:
  arch: 10
  tests: 9
final_score: 19
bonus: 1
level: "Excellent"
---

### Strengths

Clean architecture and thorough tests.
""",
            encoding="utf-8",
        )
        (course_dir / "reports" / "report_02_beta.md").write_text(
            """---
id: "team-beta"
name: "Team Beta"
subtitle: "Retrieval pipeline"
members:
  - "Claire Moreau"
scores:
  arch: 6
  tests: 7
final_score: 13
level: "Good"
---

### Feedback

Solid start, add edge-case tests.
""",
            encoding="utf-8",
        )
        extra_sections += """
assessments:
  rubric: "docs/rubric.md"
  peer_review: "docs/peer.md"
  final_exam: "quizzes/final.md"
  reports:
    dir: "reports"
    title: "Cohort 2026 Results"
"""

    (course_dir / "course.yaml").write_text(
        f"""schema_version: "1"
title: "Studio Engineering"
code: "ENG-201"
subtitle: "Applied systems design"
description: "Offline-first course description."
organization: "Polytechnique Lab"
duration: "8h"
language: "{language}"
theme:
  accent: "#1e3a8a"
{layout_yaml}
defaults:
  first_session_open: true
  unlock_all: false
sessions:
  - id: "s1"
    title: "Foundations"
    subtitle: "Contracts and testing"
    duration: "3h"
    lesson: "lessons/s1.md"
    slides:
      html: "slides/s1.html"
    lab: "labs/s1.md"
    quiz: "quizzes/s1.md"
    solution: "solutions/s1.md"
  - id: "s2"
    title: "Advanced Topics"
    subtitle: "Scaling patterns"
    duration: "5h"
    lesson: "lessons/s2.md"
{extra_sections}
""",
        encoding="utf-8",
    )
    return course_dir


def _assert_offline_and_no_inline_scripts(html: str) -> None:
    assert not re.search(r'(?:src|href)=["\']https?://', html)
    assert "<script>" not in html


def test_course_home_syllabus_resume_and_sidebar_contract(tmp_path: Path) -> None:
    course_dir = _write_studio_course(
        tmp_path,
        "home-studio",
        layout_yaml="layout:\n  sidebar_collapsed: false\n  show_durations: true\n",
        include_resources=True,
        include_assessments=True,
    )
    config = _make_config(
        tmp_path,
        [CourseEntry(slug="home-studio", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        resp = client.get("/c/home-studio")
        assert resp.status_code == 200
        html = resp.text
        _assert_offline_and_no_inline_scripts(html)

        # Migrated Swiss Academic Studio shell (no legacy CSS or heavy runtimes)
        assert "sas-topbar" in html
        assert "studio-subbar" not in html
        assert "polymd.css" not in html
        assert "tailwind.min.css" not in html
        assert "alpine.min.js" not in html
        assert "mermaid.min.js" not in html
        assert "katex.min.js" not in html
        assert "/static/js/course-shell.js" in html

        # Single main landmark, collapsible Course sidebar & mobile drawer hooks
        assert '<main id="main-content"' in html
        assert 'data-course-shell' in html
        assert 'data-course-slug="home-studio"' in html
        assert 'data-sidebar-default-collapsed="false"' in html
        assert 'data-course-sidebar' in html
        assert 'data-sidebar-toggle' in html
        assert 'data-drawer-open' in html
        assert 'data-drawer-backdrop' in html
        assert '/c/home-studio/resources' in html
        assert '/c/home-studio/assessments' in html
        assert '/c/home-studio/session/s1' in html
        assert '/c/home-studio/session/s2' in html
        # Course Admin hidden for students
        assert '/c/home-studio/admin' not in html
        # Drip status reflected in sidebar for open s1 and locked s2
        assert 'data-sidebar-session-state="open"' in html
        assert 'data-sidebar-session-state="locked"' in html

        # No duplicated Drip progress pill in header, no 3-view switcher
        assert "data-drip-progress-pill" not in html
        assert "data-sessions-view-switcher" not in html
        assert "data-sessions-view=" not in html
        assert "workbench-home" not in html

        # Single primary Start/Resume CTA
        assert 'data-primary-cta' in html
        assert '/c/home-studio/session/s1' in html

        # Editorial syllabus with one-click Content Type launch chips
        for ct in ("lesson", "slides", "lab", "quiz", "solution"):
            assert f"/c/home-studio/session/s1?tab={ct}" in html
        assert "sas-badge-danger" not in html
        # Students must NOT see teacher-only Slide Presenter launch action
        assert "/c/home-studio/slides/s1" not in html

        # Durations visible when show_durations is true
        assert "8h" in html
        assert "3h" in html
        assert "5h" in html

        # Clear separation: Instructor-published Drip progressbar vs browser-local study tracker
        assert 'role="progressbar"' in html
        assert "Instructor-published" in html
        assert "this browser" in html
        assert "data-study-summary" in html
        assert 'data-study-session-id="s1"' in html
        assert "data-study-toggle" in html
        assert "Quick links" in html

        # Unlocking solution turns its launch chip crimson (sas-badge-danger)
        app.state.polymd.drip_repo.set_visibility("home-studio", "s1", "solution", True)
        unlocked_html = client.get("/c/home-studio").text
        assert "sas-badge-danger" in unlocked_html


def test_course_home_sidebar_collapsed_default_and_teacher_presenter_cta(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("S_PASS", "stud-secret")
    monkeypatch.setenv("T_PASS", "teach-secret")
    course_dir = _write_studio_course(
        tmp_path,
        "home-collapsed",
        layout_yaml="layout:\n  sidebar_collapsed: true\n  show_durations: true\n",
        include_resources=False,
        include_assessments=False,
    )
    config = _make_config(
        tmp_path,
        [
            CourseEntry(
                slug="home-collapsed",
                source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
                access=CourseAccessConfig(
                    mode="password",
                    student_password_env="S_PASS",
                    teacher_password_env="T_PASS",
                ),
            )
        ],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        login = client.post(
            "/c/home-collapsed/login",
            data={"password": "teach-secret"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        # Open session 2 so Resume CTA targets the latest open session (s2)
        app.state.polymd.drip_repo.set_visibility("home-collapsed", "s2", "lesson", True)
        html = client.get("/c/home-collapsed").text

        assert 'data-sidebar-default-collapsed="true"' in html
        assert 'data-sidebar-collapsed="true"' in html
        # Teacher sees Course Admin link in sidebar and Slide Presenter launch button on s1
        assert "/c/home-collapsed/admin" in html
        assert "/c/home-collapsed/slides/s1" in html
        # Role banner shown softly
        assert "Teacher mode" in html
        # Primary CTA resumes latest open session (s2)
        assert re.search(
            r'data-primary-cta\s+href="/c/home-collapsed/session/s2"',
            html,
        )
        assert "Resume session" in html
        # Optional Resources/Assessments stay absent when unconfigured
        assert "/c/home-collapsed/resources" not in html
        assert "/c/home-collapsed/assessments" not in html


def test_course_home_hides_durations_when_disabled(tmp_path: Path) -> None:
    course_dir = _write_studio_course(
        tmp_path,
        "no-dur",
        layout_yaml="layout:\n  show_durations: false\n",
    )
    config = _make_config(
        tmp_path,
        [CourseEntry(slug="no-dur", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    with TestClient(create_app(config, _make_settings(tmp_path), run_startup_sync=False)) as client:
        html = client.get("/c/no-dur").text
        assert 'data-duration-badge' not in html
        assert ">8h<" not in html
        assert ">3h<" not in html
        assert ">5h<" not in html


def test_session_view_swiss_studio_header_responsive_toc_and_crimson_solution(
    tmp_path: Path,
) -> None:
    course_dir = _write_studio_course(
        tmp_path,
        "studio-sess",
        language="fr",
        layout_yaml='layout:\n  show_toc: true\n  content_width: "wide"\n  show_durations: false\n',
    )
    config = _make_config(
        tmp_path,
        [CourseEntry(slug="studio-sess", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        html = client.get("/c/studio-sess/session/s1").text
        _assert_offline_and_no_inline_scripts(html)
        # Migrated Swiss Academic Studio shell (no legacy CSS or Alpine/Tailwind)
        assert "sas-topbar" in html
        assert "studio-subbar" not in html
        assert "polymd.css" not in html
        assert "tailwind.min.css" not in html
        assert "alpine.min.js" not in html
        assert "/static/js/course-shell.js" in html
        assert "/static/js/reading-progress.js" in html
        assert "/static/js/session-reader.js" in html
        assert 'data-course-sidebar' in html
        assert 'data-mark-session-visited="s1"' in html

        # Single compact Session header with segmented tabs & ZERO duplicated download controls
        assert "sas-session-header" in html
        assert "studio-doc-toolbar" not in html
        assert html.count('href="/c/studio-sess/download/session/s1/lesson"') == 1
        assert "sas-segmented-tabs" in html
        assert "is-solution" in html
        assert "content-width-wide" in html
        assert "data-duration-badge" not in html
        assert html.count('aria-label="Sommaire"') == 1
        assert html.count('aria-label="Navigation principale"') == 1
        assert "sas-reading-progress" in html

        # Responsive TOC: desktop sticky aside + mobile <details> collapsed by default
        assert "sas-toc-aside" in html
        assert re.search(r'<details[^>]*class="sas-toc-mobile"[^>]*data-toc-mobile', html)
        details_match = re.search(r"<details[^>]*data-toc-mobile[^>]*>", html)
        assert details_match is not None
        assert " open" not in details_match.group(0)

        # Full-title Next Session pagination (s1 -> s2 "Advanced Topics")
        assert "sas-session-pager" in html
        assert "Advanced Topics" in html

        # Unlock solution and verify crimson solution styling + single download link
        app.state.polymd.drip_repo.set_visibility("studio-sess", "s1", "solution", True)
        sol_html = client.get("/c/studio-sess/session/s1?tab=solution").text
        assert "sas-toc-card-solution" in sol_html
        assert "sas-badge-danger" in sol_html
        assert sol_html.count('href="/c/studio-sess/download/session/s1/solution"') == 1
        assert "SOLUTION_MARKER_40_XYZ" in sol_html

        # Visiting s2 shows full-title Previous Session pagination ("Foundations")
        app.state.polymd.drip_repo.set_visibility("studio-sess", "s2", "lesson", True)
        s2_html = client.get("/c/studio-sess/session/s2").text
        assert "sas-session-pager" in s2_html
        assert "Foundations" in s2_html


def test_session_view_honors_show_toc_false_and_standard_width(tmp_path: Path) -> None:
    course_dir = _write_studio_course(
        tmp_path,
        "no-toc",
        layout_yaml='layout:\n  show_toc: false\n  content_width: "standard"\n',
    )
    config = _make_config(
        tmp_path,
        [CourseEntry(slug="no-toc", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    with TestClient(create_app(config, _make_settings(tmp_path), run_startup_sync=False)) as client:
        html = client.get("/c/no-toc/session/s1").text
        assert "content-width-standard" in html
        assert 'aria-label="Table of contents"' not in html
        assert "sas-toc-card" not in html
        assert "sas-toc-mobile" not in html


def test_session_view_default_tab_resolution_and_fallbacks(tmp_path: Path) -> None:
    # Configured and unlocked default_tab -> opens lab
    lab_dir = _write_studio_course(
        tmp_path,
        "def-lab",
        layout_yaml='layout:\n  default_tab: "lab"\n',
    )
    # Configured but locked default_tab -> falls back to lesson without leaking secret
    sol_dir = _write_studio_course(
        tmp_path,
        "def-sol-locked",
        layout_yaml='layout:\n  default_tab: "solution"\n',
    )
    config = _make_config(
        tmp_path,
        [
            CourseEntry(slug="def-lab", source=LocalCourseSource(path=str(lab_dir), resolved_path=lab_dir)),
            CourseEntry(slug="def-sol-locked", source=LocalCourseSource(path=str(sol_dir), resolved_path=sol_dir)),
        ],
    )
    with TestClient(create_app(config, _make_settings(tmp_path), run_startup_sync=False)) as client:
        lab_html = client.get("/c/def-lab/session/s1").text
        assert re.search(r'id="tab-lab"[^>]*aria-selected="true"', lab_html) or re.search(
            r'aria-selected="true"[^>]*id="tab-lab"', lab_html
        )
        assert "sas-lab-starter" in lab_html
        assert "Lab Starter Kit" in lab_html
        assert "data-copy-live" in lab_html
        assert "data-copied-toast=" in lab_html
        assert 'data-copy-target="lab-cmd-0"' in lab_html
        assert 'data-copy-target="lab-cmd-1"' in lab_html

        # Explicit ?tab= overrides layout.default_tab
        quiz_html = client.get("/c/def-lab/session/s1?tab=quiz").text
        assert "data-quiz-form" in quiz_html
        assert "data-correct" not in quiz_html
        assert "sas-quiz-wrap" in quiz_html

        # Locked default_tab falls back to lesson
        sol_html = client.get("/c/def-sol-locked/session/s1").text
        assert re.search(r'id="tab-lesson"[^>]*aria-selected="true"', sol_html) or re.search(
            r'aria-selected="true"[^>]*id="tab-lesson"', sol_html
        )
        assert "SOLUTION_MARKER_40_XYZ" not in sol_html

        # Explicit ?tab=solution shows calm semantic locked panel without leaking secret
        locked_sol_html = client.get("/c/def-sol-locked/session/s1?tab=solution").text
        assert "sas-locked-panel" in locked_sol_html
        assert "SOLUTION_MARKER_40_XYZ" not in locked_sol_html


def test_resources_split_explorer_filter_pills_preview_and_search_html(
    tmp_path: Path,
) -> None:
    course_dir = _write_studio_course(
        tmp_path,
        "res-studio",
        language="fr",
        include_resources=True,
    )
    config = _make_config(
        tmp_path,
        [CourseEntry(slug="res-studio", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    with TestClient(create_app(config, _make_settings(tmp_path), run_startup_sync=False)) as client:
        resp = client.get("/c/res-studio/resources")
        assert resp.status_code == 200
        html = resp.text
        _assert_offline_and_no_inline_scripts(html)

        assert "sas-pill-tabs" in html
        assert "sas-split-5-7" in html
        assert "/static/js/resources-explorer.js" in html
        assert "data-collection-back" in html
        assert "data-collection-cat-pill" in html
        assert "data-collection-tag-pill" in html
        assert "data-collection-preview" in html
        assert "data-collection-hl-count" in html
        assert 'data-collection-item-tpl="REF-01"' in html
        assert 'data-collection-item-tpl="REF-02"' in html
        assert "/api/c/res-studio/collections/library/search" in html
        assert "/c/res-studio/download/collection/library/alpha.md" in html
        assert 'aria-live="polite"' in html

        # Search API includes rendered HTML for live preview pane
        search = client.get(
            "/api/c/res-studio/collections/library/search",
            params={"q": "reseau"},
        )
        assert search.status_code == 200
        payload = search.json()
        assert payload["count"] == 1
        assert payload["items"][0]["id"] == "REF-01"
        assert "sockets" in payload["items"][0]["html"]


def test_assessments_two_level_cohort_navigation_and_eval_score_pills(
    tmp_path: Path,
) -> None:
    course_dir = _write_studio_course(
        tmp_path,
        "assess-studio",
        language="fr",
        include_assessments=True,
    )
    config = _make_config(
        tmp_path,
        [CourseEntry(slug="assess-studio", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    with TestClient(create_app(config, _make_settings(tmp_path), run_startup_sync=False)) as client:
        resp = client.get("/c/assess-studio/assessments")
        assert resp.status_code == 200
        html = resp.text
        _assert_offline_and_no_inline_scripts(html)

        # Migrated Swiss Academic Studio shell & zero legacy CSS
        assert "sas-topbar" in html
        assert "polymd.css" not in html
        assert "tailwind.min.css" not in html
        assert "alpine.min.js" not in html
        assert "/static/js/assessments-ui.js" in html

        # Level-1 pill tabs
        assert "sas-pill-tabs" in html
        assert 'id="tab-assess-rubric"' in html
        assert 'id="tab-assess-peer_review"' in html
        assert 'id="tab-assess-final_exam"' in html
        assert 'id="tab-assess-reports"' in html

        # Streamlined sortable leaderboard (no redundant card grid)
        assert "sas-kpi-grid" in html
        assert "data-cohort-leaderboard" in html
        assert "studio-cohort-cards-grid" not in html
        assert "studio-team-overview-card" not in html
        assert 'href="?view=reports&amp;team=team-alpha"' in html
        assert 'href="?view=reports&amp;team=team-beta"' in html
        assert "Ouvrir le rapport" in html

        # Team report detail navigation & high/partial score chips
        assert "sas-report-topbar" in html
        assert "data-cohort-overview-btn" in html
        assert "data-cohort-team-select" in html
        assert "data-cohort-prev-btn" in html
        assert "data-cohort-next-btn" in html
        assert "sas-report-score-pill" in html
        assert "is-high" in html
        assert "is-partial" in html

        # Existing sensitive contracts preserved
        assert "data-quiz-form" in html
        assert "data-quiz-session-id" not in html
        assert 'class="sas-rank-badge sas-mono tabular-nums">#1<' in html
        assert 'aria-valuenow="19"' in html
        assert 'aria-valuenow="13"' in html


def test_resources_offline_template_preserves_metadata_badges_and_lab_uses_single_col_when_no_aside(
    tmp_path: Path,
) -> None:
    import subprocess

    course_dir = tmp_path / "lab-meta-course"
    (course_dir / "s1").mkdir(parents=True)
    (course_dir / "s1" / "lab.md").write_text(
        "---\ntitle: Quick Lab\n---\n\nJust a short paragraph with no headings.\n",
        encoding="utf-8",
    )
    (course_dir / "refs").mkdir(parents=True)
    (course_dir / "refs" / "item1.md").write_text(
        "---\nid: REF-01\ntitle: Socket API\ncategory: net\nmetadata:\n  difficulty: hard\n---\n\nBody.\n",
        encoding="utf-8",
    )
    (course_dir / "course.yaml").write_text(
        """schema_version: "1"
title: "Lab Meta Course"
language: "en"
sessions:
  - id: "s1"
    title: "Session 1"
    lab: "s1/lab.md"
resources:
  collections:
    - id: "refs"
      title: "References"
      dir: "refs"
""",
        encoding="utf-8",
    )
    config = _make_config(
        tmp_path,
        [CourseEntry(slug="lab-meta", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    with TestClient(create_app(config, _make_settings(tmp_path), run_startup_sync=False)) as client:
        lab_resp = client.get("/c/lab-meta/session/s1?tab=lab")
        assert lab_resp.status_code == 200
        assert "sas-reader-single" in lab_resp.text

        res_resp = client.get("/c/lab-meta/resources")
        assert res_resp.status_code == 200
        assert "data-item-metadata=" in res_resp.text
        assert "difficulty" in res_resp.text

    # Behavioral check: resources-explorer.js reads data-item-metadata when switching offline before search API.
    js_check = """
const fs = require('fs');
const code = fs.readFileSync('src/polymd/web/static/js/resources-explorer.js', 'utf8');
if (!code.includes('data-item-metadata')) {
  console.error('FAIL: resources-explorer.js does not read data-item-metadata');
  process.exit(1);
}
console.log('OK');
"""
    proc = subprocess.run(["node", "-e", js_check], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"node failed: {proc.stderr or proc.stdout}"

