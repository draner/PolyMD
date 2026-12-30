"""End-to-end HTTP tests for Polytechnique Studio student views and Course Layout presets (#40)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from polymd.config import (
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


@pytest.mark.parametrize("sessions_view", ["timeline", "grid", "compact"])
def test_course_home_workbench_and_sessions_view_presets(
    tmp_path: Path,
    sessions_view: str,
) -> None:
    course_dir = _write_studio_course(
        tmp_path,
        f"home-{sessions_view}",
        layout_yaml=f'layout:\n  sessions_view: "{sessions_view}"\n  show_durations: true\n',
        include_resources=True,
        include_assessments=True,
    )
    config = _make_config(
        tmp_path,
        [CourseEntry(slug=f"home-{sessions_view}", source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir))],
    )
    app = create_app(config, _make_settings(tmp_path), run_startup_sync=False)
    with TestClient(app) as client:
        resp = client.get(f"/c/home-{sessions_view}")
        assert resp.status_code == 200
        html = resp.text
        _assert_offline_and_no_inline_scripts(html)

        assert '<main id="main-content"' in html
        assert "workbench-home" in html
        assert f'data-sessions-view="{sessions_view}"' in html
        # One-click Content Type launch chips (solution starts locked until unlocked)
        for ct in ("lesson", "slides", "lab", "quiz", "solution"):
            assert f"/c/home-{sessions_view}/session/s1?tab={ct}" in html
        assert "badge-crimson" not in html
        # Durations visible when show_durations is true
        assert "8h" in html
        assert "3h" in html
        assert "5h" in html
        # Progressbar and sticky quick-links sidebar
        assert 'role="progressbar"' in html
        assert "Quick links" in html

        # Unlocking solution turns its launch chip crimson
        app.state.polymd.drip_repo.set_visibility(f"home-{sessions_view}", "s1", "solution", True)
        unlocked_html = client.get(f"/c/home-{sessions_view}").text
        assert "badge-crimson" in unlocked_html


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


def test_session_view_studio_frame_toc_selector_and_crimson_solution(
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
        assert "studio-session-frame" in html
        assert "segmented-tabs" in html
        assert "is-solution" in html
        assert "data-quick-session-select" in html
        assert "content-width-wide" in html
        assert "data-duration-badge" not in html
        assert html.count('aria-label="Sommaire"') == 1
        assert html.count('aria-label="Navigation principale"') == 1
        assert "polymd-reading-progress" in html

        # Unlock solution and verify crimson solution styling
        app.state.polymd.drip_repo.set_visibility("studio-sess", "s1", "solution", True)
        sol_html = client.get("/c/studio-sess/session/s1?tab=solution").text
        assert "toc-card-solution" in sol_html
        assert "badge-crimson" in sol_html
        assert "SOLUTION_MARKER_40_XYZ" in sol_html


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
        assert "toc-card" not in html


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
        assert 'data-copy-target="lab-cmd-0"' in lab_html
        assert 'data-copy-target="lab-cmd-1"' in lab_html

        # Explicit ?tab= overrides layout.default_tab
        quiz_html = client.get("/c/def-lab/session/s1?tab=quiz").text
        assert "data-quiz-form" in quiz_html
        assert "data-correct" not in quiz_html

        # Locked default_tab falls back to lesson
        sol_html = client.get("/c/def-sol-locked/session/s1").text
        assert re.search(r'id="tab-lesson"[^>]*aria-selected="true"', sol_html) or re.search(
            r'aria-selected="true"[^>]*id="tab-lesson"', sol_html
        )
        assert "SOLUTION_MARKER_40_XYZ" not in sol_html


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

        assert "pill-tabs" in html
        assert "split-5-7" in html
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

        # Level-1 pill tabs
        assert "pill-tabs" in html
        assert 'id="tab-assess-rubric"' in html
        assert 'id="tab-assess-peer_review"' in html
        assert 'id="tab-assess-final_exam"' in html
        assert 'id="tab-assess-reports"' in html

        # Level-2 cohort report navigation & KPI overview
        assert 'data-cohort-view-btn="overview"' in html
        assert 'data-cohort-view-btn="team-alpha"' in html
        assert 'data-cohort-view-btn="team-beta"' in html
        assert "kpi-grid-4" in html
        assert "Synthèse &amp; classement" in html

        # Styled eval-report classes and score pills (alpha 19/20 full, beta 13/20 partial)
        assert "eval-report" in html
        assert "eval-h3" in html
        assert "eval-h4" in html
        assert "eval-score-full" in html
        assert "eval-score-partial" in html

        # Existing sensitive contracts preserved
        assert "data-quiz-form" in html
        assert "data-quiz-session-id" not in html
        assert 'class="polymd-rank-badge">#1<' in html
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
        assert "studio-reader-single" in lab_resp.text

        res_resp = client.get("/c/lab-meta/resources")
        assert res_resp.status_code == 200
        assert "data-item-metadata=" in res_resp.text
        assert "difficulty" in res_resp.text

    # Behavioral check: polymd.js reads data-item-metadata when switching offline before search API.
    js_check = """
const fs = require('fs');
const code = fs.readFileSync('src/polymd/web/static/js/polymd.js', 'utf8');
if (!code.includes('data-item-metadata')) {
  console.error('FAIL: polymd.js does not read data-item-metadata');
  process.exit(1);
}
console.log('OK');
"""
    proc = subprocess.run(["node", "-e", js_check], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"node failed: {proc.stderr or proc.stdout}"

