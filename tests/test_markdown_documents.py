"""Tests for typed lesson, solution, and page document parsers."""

from __future__ import annotations

from pathlib import Path

import pytest

from polymd.config.exceptions import PathTraversalError
from polymd.markdown import (
    Diagnostic,
    DocumentParseError,
    FrontmatterError,
    LessonDocument,
    MarkdownError,
    PageDocument,
    ParsedFrontmatter,
    RenderedMarkdown,
    SolutionDocument,
    TocEntry,
    embed_local_images_base64,
    export_standalone_markdown,
    normalize_symbols,
    parse_lesson,
    parse_page,
    parse_solution,
    render_markdown,
    split_frontmatter,
)


def test_markdown_package_reexports_public_contract() -> None:
    for symbol in (
        Diagnostic,
        DocumentParseError,
        FrontmatterError,
        LessonDocument,
        MarkdownError,
        PageDocument,
        ParsedFrontmatter,
        RenderedMarkdown,
        SolutionDocument,
        TocEntry,
        embed_local_images_base64,
        export_standalone_markdown,
        normalize_symbols,
        parse_lesson,
        parse_page,
        parse_solution,
        render_markdown,
        split_frontmatter,
    ):
        assert symbol is not None


def test_parse_lesson_with_frontmatter_and_rich_body(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    lesson_file = course_root / "sessions" / "01" / "lesson.md"
    lesson_file.parent.mkdir(parents=True)
    lesson_file.write_text(
        "---\n"
        'title: "Foundations of Multi-Agent Systems"\n'
        'duration: "2h"\n'
        'summary: "ReAct loops and tool calling."\n'
        "custom_tag: core\n"
        "---\n\n"
        "# Foundations\n\n"
        "## Objectives\n\n"
        "> [!NOTE]\n"
        "> Remember $E = mc^2$.\n\n"
        "### Key Concepts\n\n"
        "```python\nprint('ok')\n```\n",
        encoding="utf-8",
    )

    doc = parse_lesson(lesson_file, course_root)
    assert isinstance(doc, LessonDocument)
    assert doc.title == "Foundations of Multi-Agent Systems"
    assert doc.duration == "2h"
    assert doc.summary == "ReAct loops and tool calling."
    assert doc.metadata["custom_tag"] == "core"
    assert doc.raw_markdown.lstrip().startswith("# Foundations")
    assert 'class="polymd-alert polymd-alert-note"' in doc.html
    assert "$E = mc^2$" in doc.html
    assert "polymd-copy-btn" in doc.html
    assert doc.toc == (
        TocEntry(level=2, id="objectives", text="Objectives"),
        TocEntry(level=3, id="key-concepts", text="Key Concepts"),
    )
    assert doc.diagnostics == ()


def test_parse_lesson_without_frontmatter_succeeds(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    lesson_file = course_root / "lesson.md"
    lesson_file.parent.mkdir(parents=True)
    lesson_file.write_text("## Section One\n\nPlain Markdown.\n", encoding="utf-8")

    doc = parse_lesson(Path("lesson.md"), course_root)
    assert doc.title is None
    assert doc.duration is None
    assert doc.summary is None
    assert doc.metadata == {}
    assert doc.toc == (TocEntry(level=2, id="section-one", text="Section One"),)
    assert doc.diagnostics == ()


def test_parse_solution_returns_distinct_solution_document(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    sol_file = course_root / "sessions" / "01" / "solution.md"
    sol_file.parent.mkdir(parents=True)
    sol_file.write_text(
        '---\ntitle: "Lab 1 Solution"\nduration: "30m"\nsummary: "Reference fix."\n---\n'
        "## Approach\n\nDone.\n",
        encoding="utf-8",
    )

    doc = parse_solution(sol_file, course_root)
    assert isinstance(doc, SolutionDocument)
    assert not isinstance(doc, LessonDocument)
    assert doc.title == "Lab 1 Solution"
    assert doc.duration == "30m"
    assert doc.summary == "Reference fix."
    assert '<h2 id="approach">Approach</h2>' in doc.html
    assert doc.diagnostics == ()


def test_parse_page_extracts_title_description_and_html(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    page_file = course_root / "assessments" / "rubric.md"
    page_file.parent.mkdir(parents=True)
    page_file.write_text(
        '---\ntitle: "Grading Rubric"\ndescription: "Criteria out of 20."\n---\n'
        "## Criteria\n\n| Key | Weight |\n| --- | --- |\n| c1 | 5 |\n",
        encoding="utf-8",
    )

    doc = parse_page(page_file, course_root)
    assert isinstance(doc, PageDocument)
    assert doc.title == "Grading Rubric"
    assert doc.description == "Criteria out of 20."
    assert "<table>" in doc.html
    assert doc.toc == (TocEntry(level=2, id="criteria", text="Criteria"),)
    assert doc.diagnostics == ()


def test_parse_documents_reject_traversal_and_malformed_frontmatter(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    course_root.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("# Secret\n", encoding="utf-8")

    with pytest.raises(PathTraversalError):
        parse_lesson(outside, course_root)
    with pytest.raises(PathTraversalError):
        parse_solution(Path("../outside.md"), course_root)
    with pytest.raises(PathTraversalError):
        parse_page(Path("../outside.md"), course_root)

    broken = course_root / "broken.md"
    broken.write_text("---\ntitle: [bad\n---\nBody\n", encoding="utf-8")
    with pytest.raises(FrontmatterError):
        parse_lesson(broken, course_root)


def test_parse_lesson_warns_on_non_string_metadata_fields(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    lesson = course_root / "lesson.md"
    lesson.parent.mkdir(parents=True)
    lesson.write_text("---\ntitle: [a, b]\nduration: 90\n---\n## Body\n", encoding="utf-8")

    doc = parse_lesson(lesson, course_root)
    assert doc.title is None
    assert doc.duration == "90"
    assert len(doc.diagnostics) == 1
    assert doc.diagnostics[0].severity == "warning"
    assert doc.diagnostics[0].code == "invalid_frontmatter_field"


def test_parse_lesson_raises_file_not_found_for_missing_file(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    course_root.mkdir()
    with pytest.raises(FileNotFoundError):
        parse_lesson(Path("missing.md"), course_root)
