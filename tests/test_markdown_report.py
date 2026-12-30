"""Tests for Cohort Report parser, scoring/ranking, and Markdown sanitization."""

from __future__ import annotations

from pathlib import Path

import pytest

from polymd.config.exceptions import PathTraversalError
from polymd.markdown import (
    CohortReportDocument,
    CohortSummary,
    DocumentParseError,
    ReportCriterion,
    TeamReport,
    parse_cohort_report,
    sanitize_report_markdown,
)


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_sanitize_report_markdown_strips_scripts_event_handlers_and_dangerous_tags() -> None:
    raw = (
        "## Feedback\n\n"
        "Great architecture.\n\n"
        "<script>alert('xss')</script>\n"
        "<scr<script>ipt>alert(1)</scr</script>ipt>\n"
        '<img src="ok.png" onerror="alert(1)" ONCLICK=\'evil()\'>\n'
        '<a href="javascript:alert(1)" onmouseover=alert(2)>Click</a>\n'
        '<iframe src="https://evil.example"></iframe>\n'
        '<object data="evil.swf"></object>\n'
        '<embed src="evil.swf" />\n'
        "<style>body { display: none; }</style>\n"
        "[Bad link](javascript:alert(1))\n"
        "[Safe link](https://example.org)\n"
        "<p>Clean paragraph.</p>\n\n"
        "```html\n<script>example()</script>\n```\n"
    )

    sanitized = sanitize_report_markdown(raw)
    assert "## Feedback" in sanitized
    assert "Great architecture." in sanitized
    assert "Clean paragraph." in sanitized
    lowered = sanitized.lower()
    # Outside fenced code block, zero dangerous tags or event handlers remain
    before_code = lowered.split("```html", 1)[0]
    assert "<script" not in before_code
    assert "</script" not in before_code
    assert "<iframe" not in before_code
    assert "<object" not in before_code
    assert "<embed" not in before_code
    assert "<style" not in before_code
    assert "onerror=" not in before_code
    assert "onclick=" not in before_code
    assert "onmouseover=" not in before_code
    assert "javascript:" not in before_code
    assert "[Safe link](https://example.org)" in sanitized
    # Safe code example preserved intact
    assert "```html\n<script>example()</script>\n```" in sanitized


def test_parse_cohort_report_parses_summary_computes_capped_scores_and_ranks_ties(
    tmp_path: Path,
) -> None:
    course_root = tmp_path / "course"
    reports_dir = course_root / "assessments" / "reports"
    _write(
        reports_dir / "README.md",
        "---\n"
        'cohort: "Cohort 2026"\n'
        'date: "2026-12-13"\n'
        "max_score: 20\n"
        "criteria:\n"
        '  - key: "c1"\n'
        '    label: "Architecture & CI"\n'
        "    max: 5\n"
        '  - key: "c2"\n'
        '    label: "Implementation"\n'
        "    max: 10\n"
        '  - key: "c3"\n'
        '    label: "Tests & Docs"\n'
        "    max: 5\n"
        'bonus_label: "Bonus"\n'
        "bonus_max: 2\n"
        "checks:\n"
        '  - "pytest: 120 passed"\n'
        '  - "ruff: 0 errors"\n'
        "---\n\n"
        "## Cohort Observations\n\n"
        "Strong overall delivery.\n",
    )
    # Team Alpha: omitted final_score, sum + bonus = 5 + 9 + 4.5 + 1 = 19.5
    _write(
        reports_dir / "report_alpha.md",
        "---\n"
        'id: "team-1"\n'
        'name: "Team Alpha"\n'
        'subtitle: "CLI Tooling Plugin"\n'
        'members: ["Alice Martin", "Bob Dupont"]\n'
        "scores:\n"
        "  c1: 5.0\n"
        "  c2: 9.0\n"
        "  c3: 4.5\n"
        "bonus: 1.0\n"
        'level: "Excellent"\n'
        "---\n\n"
        "## Detailed Feedback\n\n"
        "Clean plugin design. <script>alert(1)</script>\n",
    )
    # Team Beta: explicit final_score exceeds max_score -> capped at 20.0 -> wait, make tie at 19.5
    _write(
        reports_dir / "report_beta.md",
        "---\n"
        'id: "team-2"\n'
        'name: "Team Beta"\n'
        'subtitle: "Search Index"\n'
        'members: ["Chloé Bernard"]\n'
        "scores:\n"
        "  c1: 5.0\n"
        "  c2: 9.5\n"
        "  c3: 5.0\n"
        "bonus: 0.0\n"
        "final_score: 19.5\n"
        'level: "Excellent"\n'
        "---\n\n"
        "Great search accuracy.\n",
    )
    # Team Gamma: score exceeds max_score via bonus, capped at 20.0? Test separately below;
    # here Team Gamma is 3rd place with competition rank 3 (1, 1, 3)!
    _write(
        reports_dir / "report_gamma.md",
        "---\n"
        'id: "team-3"\n'
        'name: "Team Gamma"\n'
        'subtitle: "Web UI"\n'
        'members: ["David Petit"]\n'
        "scores:\n"
        "  c1: 4.0\n"
        "  c2: 8.0\n"
        "  c3: 4.0\n"
        "bonus: 0.5\n"
        'level: "Very Good"\n'
        "---\n\n"
        "Accessible layout.\n",
    )
    # Non-report markdown file should be ignored
    _write(reports_dir / "notes.md", "# Internal notes\n")

    doc = parse_cohort_report(reports_dir, course_root)
    assert isinstance(doc, CohortReportDocument)
    assert doc.diagnostics == ()

    summary = doc.summary
    assert isinstance(summary, CohortSummary)
    assert summary.cohort == "Cohort 2026"
    assert summary.date == "2026-12-13"
    assert summary.max_score == 20.0
    assert summary.criteria == (
        ReportCriterion(key="c1", label="Architecture & CI", max_score=5.0),
        ReportCriterion(key="c2", label="Implementation", max_score=10.0),
        ReportCriterion(key="c3", label="Tests & Docs", max_score=5.0),
    )
    assert summary.bonus_label == "Bonus"
    assert summary.bonus_max == 2.0
    assert summary.checks == ("pytest: 120 passed", "ruff: 0 errors")
    assert '<h2 id="cohort-observations">Cohort Observations</h2>' in summary.html

    assert len(doc.reports) == 3
    r1, r2, r3 = doc.reports
    assert isinstance(r1, TeamReport)
    assert [(r.id, r.final_score, r.rank) for r in doc.reports] == [
        ("team-1", 19.5, 1),
        ("team-2", 19.5, 1),
        ("team-3", 16.5, 3),
    ]
    assert r1.members == ("Alice Martin", "Bob Dupont")
    assert r1.scores == {"c1": 5.0, "c2": 9.0, "c3": 4.5}
    assert r1.bonus == 1.0
    assert r1.level == "Excellent"
    assert r1.filename == "report_alpha.md"
    assert r1.rel_path == "assessments/reports/report_alpha.md"
    # Sanitized markdown & HTML exclude injected script
    assert "<script>" not in r1.sanitized_markdown.lower()
    assert "<script>" not in r1.html.lower()
    assert "Clean plugin design." in r1.sanitized_markdown
    assert r2.subtitle == "Search Index"
    assert r3.rank == 3


def test_parse_cohort_report_caps_omitted_and_explicit_scores_at_max_score(
    tmp_path: Path,
) -> None:
    course_root = tmp_path / "course"
    reports_dir = course_root / "reports"
    _write(reports_dir / "README.md", "---\ncohort: \"C1\"\nmax_score: 20\n---\nSummary.\n")
    _write(
        reports_dir / "report_01.md",
        "---\n"
        'id: "t1"\n'
        'name: "Over Sum"\n'
        "scores: {c1: 10, c2: 9.5}\n"
        "bonus: 2.0\n"
        "---\n"
        "Body.\n",
    )
    _write(
        reports_dir / "report_02.md",
        "---\n"
        'id: "t2"\n'
        'name: "Over Explicit"\n'
        "scores: {c1: 10, c2: 10}\n"
        "bonus: 1.0\n"
        "final_score: 22.5\n"
        "---\n"
        "Body.\n",
    )
    _write(
        reports_dir / "report_03.md",
        "---\n"
        'id: "t3"\n'
        'name: "Normal"\n'
        "scores: {c1: 8, c2: 7}\n"
        "---\n"
        "Body.\n",
    )

    doc = parse_cohort_report(reports_dir, course_root)
    assert [(r.id, r.final_score, r.rank) for r in doc.reports] == [
        ("t1", 20.0, 1),
        ("t2", 20.0, 1),
        ("t3", 15.0, 3),
    ]


def test_parse_cohort_report_handles_missing_readme_and_rejects_traversal(
    tmp_path: Path,
) -> None:
    course_root = tmp_path / "course"
    reports_dir = course_root / "reports"
    _write(
        reports_dir / "report_solo.md",
        '---\nid: "solo"\nname: "Solo"\nscores: {c1: 12}\n---\nFeedback.\n',
    )

    doc = parse_cohort_report(reports_dir, course_root)
    assert doc.summary.max_score == 20.0
    assert any(d.severity == "warning" and d.code == "missing_report_readme" for d in doc.diagnostics)
    assert len(doc.reports) == 1
    assert doc.reports[0].final_score == 12.0
    assert doc.reports[0].rank == 1

    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(PathTraversalError):
        parse_cohort_report(outside, course_root)
    with pytest.raises(PathTraversalError):
        parse_cohort_report(Path("../outside"), course_root)
    with pytest.raises(FileNotFoundError):
        parse_cohort_report(Path("no-such-reports"), course_root)

    not_dir = _write(course_root / "file.md", "# Not a dir\n")
    with pytest.raises(DocumentParseError):
        parse_cohort_report(not_dir, course_root)

