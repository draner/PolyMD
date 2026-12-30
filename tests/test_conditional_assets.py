"""Tests for conditional Mermaid and KaTeX runtime detection and template loading."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from polymd.config import (
    RuntimeSettings,
    load_platform_config,
)
from polymd.markdown import detect_rich_assets
from polymd.web import create_app


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _test_settings(tmp_path: Path) -> RuntimeSettings:
    return RuntimeSettings(
        env="development",
        admin_key="admin-secret",
        auth_secret_key="0123456789abcdef0123456789abcdef",
        cookie_secure=False,
        database_url=f"sqlite:///{(tmp_path / 'data' / 'test.db').as_posix()}",
    )


def test_detect_rich_assets_handles_mermaid_katex_and_code_exclusions() -> None:
    assert detect_rich_assets(None, "", "<p>Plain text only.</p>") == (False, False)
    assert detect_rich_assets("<p>Price is $5 and $10.</p>") == (False, False)
    assert detect_rich_assets("<pre><code>$x + y$</code></pre>") == (False, False)
    assert detect_rich_assets("<code>$x + y$</code>") == (False, False)

    assert detect_rich_assets(
        '<div class="polymd-mermaid"><pre class="mermaid">graph TD; A-->B;</pre></div>'
    ) == (True, False)
    assert detect_rich_assets("<p>Euler: $e^{i\\pi} + 1 = 0$.</p>") == (False, True)
    assert detect_rich_assets("<p>$$\\int_0^1 x\\,dx$$</p>") == (False, True)
    assert detect_rich_assets("<p>Inline \\(a+b\\) math.</p>") == (False, True)
    assert detect_rich_assets("<p>Display \\[a+b\\] math.</p>") == (False, True)

    assert detect_rich_assets(
        '<div class="polymd-mermaid"><pre class="mermaid">flowchart LR; A-->B;</pre></div>',
        "<p>Energy $E=mc^2$.</p>",
    ) == (True, True)


def test_conditional_heavy_runtimes_across_routes(tmp_path: Path) -> None:
    course_dir = tmp_path / "demo"
    _write(
        course_dir / "course.yaml",
        """schema_version: "1"
title: "Rich Assets Demo"
code: "RAD-101"
language: "en"
defaults:
  unlock_all: true
sessions:
  - id: "plain"
    title: "Plain Lesson"
    lesson: "lessons/plain.md"
  - id: "diagram"
    title: "Mermaid Lesson"
    lesson: "lessons/diagram.md"
  - id: "math"
    title: "Math Lesson"
    lesson: "lessons/math.md"
resources:
  collections:
    - id: "notes"
      title: "Study Notes"
      dir: "notes"
""",
    )
    _write(course_dir / "lessons" / "plain.md", "# Plain\n\nJust regular prose.\n")
    _write(
        course_dir / "lessons" / "diagram.md",
        "# Diagram\n\n```mermaid\nflowchart LR\n  A --> B\n```\n",
    )
    _write(course_dir / "lessons" / "math.md", "# Math\n\nConsider $x^2 + y^2 = r^2$.\n")
    _write(
        course_dir / "notes" / "01_plain.md",
        "---\nid: N-01\ntitle: Plain Note\ncategory: Core\ntags: [intro]\nsummary: No math.\n---\n\nHello.\n",
    )
    _write(
        course_dir / "notes" / "02_rich.md",
        "---\nid: N-02\ntitle: Rich Note\ncategory: Core\ntags: [math]\nsummary: Has math.\n---\n\nFormula: $$\\sum_{i=1}^n i$$\n\n```mermaid\ngraph TD; X-->Y;\n```\n",
    )

    cfg_path = _write(
        tmp_path / "polymd.yaml",
        f"""platform:
  title: "PolyMD"
  default_language: "en"
  data_dir: "{(tmp_path / 'data').as_posix()}"
  sync_on_startup: false
courses:
  - slug: "demo"
    listed: true
    source:
      type: "local"
      path: "{course_dir.as_posix()}"
    access:
      mode: "public"
""",
    )
    config = load_platform_config(cfg_path)
    with TestClient(create_app(config, _test_settings(tmp_path))) as client:
        for path in ("/", "/login", "/c/demo/login", "/missing-route"):
            html = client.get(path).text
            assert "mermaid.min.js" not in html, f"Unexpected Mermaid on {path}"
            assert "katex.min.js" not in html, f"Unexpected KaTeX JS on {path}"
            assert "katex.min.css" not in html, f"Unexpected KaTeX CSS on {path}"

        plain_html = client.get("/c/demo/session/plain").text
        assert "mermaid.min.js" not in plain_html
        assert "katex.min.js" not in plain_html
        assert "katex.min.css" not in plain_html

        diagram_html = client.get("/c/demo/session/diagram").text
        assert "mermaid.min.js" in diagram_html
        assert "katex.min.js" not in diagram_html
        assert "katex.min.css" not in diagram_html

        math_html = client.get("/c/demo/session/math").text
        assert "mermaid.min.js" not in math_html
        assert "katex.min.css" in math_html
        assert "katex.min.js" in math_html
        assert "auto-render.min.js" in math_html

        # Resources page must inspect ALL collection items (item #2 has math & mermaid).
        resources_html = client.get("/c/demo/resources").text
        assert "mermaid.min.js" in resources_html
        assert "katex.min.css" in resources_html
        assert "katex.min.js" in resources_html


def test_quiz_explanation_rich_assets_do_not_load_pre_submit(tmp_path: Path) -> None:
    course_dir = tmp_path / "quiz-course"
    course_dir.mkdir(parents=True, exist_ok=True)
    (course_dir / "q.md").write_text(
        """---
title: "Plain Quiz"
---

## Q1

What is 1 + 1?

- [x] A) 2
- [ ] B) 3

> Explanation: In math, $1 + 1 = 2$.
""",
        encoding="utf-8",
    )
    (course_dir / "course.yaml").write_text(
        """schema_version: "1"
title: "Quiz Course"
code: "QZ-1"
language: "en"
sessions:
  - id: "s1"
    title: "Session 1"
    quiz: "q.md"
    default_visible:
      quiz: true
assessments:
  final_exam: "q.md"
""",
        encoding="utf-8",
    )
    cfg_path = tmp_path / "polymd-quiz.yaml"
    cfg_path.write_text(
        f"""platform:
  title: "Quiz Studio"
  default_language: "en"
  data_dir: "{(tmp_path / 'qdata').as_posix()}"
  sync_on_startup: false
courses:
  - slug: "qc"
    listed: true
    source:
      type: "local"
      path: "{course_dir.as_posix()}"
    access:
      mode: "public"
""",
        encoding="utf-8",
    )
    with TestClient(create_app(load_platform_config(cfg_path), _test_settings(tmp_path))) as client:
        for path in ("/c/qc/session/s1?tab=quiz", "/c/qc/assessments?view=final_exam"):
            html = client.get(path).text
            assert "katex.min.js" not in html, f"Explanation leaked KaTeX load on {path}"
            assert "mermaid.min.js" not in html, f"Explanation leaked Mermaid load on {path}"
            assert html.count('src="/static/js/quiz-engine.js"') == 1


