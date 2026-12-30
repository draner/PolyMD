"""Typed parsers for ``lesson``, ``solution``, and ``page`` Markdown documents."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from polymd.markdown.exporter import confine_path_to_course
from polymd.markdown.frontmatter import split_frontmatter
from polymd.markdown.models import Diagnostic, LessonDocument, PageDocument, SolutionDocument
from polymd.markdown.renderer import RenderedMarkdown, render_markdown


def _extract_optional_str(
    metadata: dict[str, Any],
    key: str,
    *,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> str | None:
    if key not in metadata or metadata[key] is None:
        return None
    value = metadata[key]
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        text = str(value).strip()
        return text or None
    diagnostics.append(
        Diagnostic(
            severity="warning",
            code="invalid_frontmatter_field",
            message=f"Frontmatter field '{key}' should be a scalar string, got {type(value).__name__}.",
            path=rel_path,
        )
    )
    return None


def _load_and_render(
    path: Path,
    course_root: Path,
) -> tuple[str, dict[str, Any], str, RenderedMarkdown]:
    safe_path = confine_path_to_course(path, course_root, must_exist=True)
    rel_path = safe_path.relative_to(course_root.resolve()).as_posix()
    raw_text = safe_path.read_text(encoding="utf-8")
    parsed = split_frontmatter(raw_text, source=rel_path)
    rendered = render_markdown(parsed.body)
    return rel_path, parsed.metadata, parsed.body, rendered


def parse_lesson(path: Path, course_root: Path) -> LessonDocument:
    """Parse a ``lesson`` Markdown document confined to ``course_root``."""
    rel_path, metadata, body, rendered = _load_and_render(path, course_root)
    diagnostics: list[Diagnostic] = []
    return LessonDocument(
        title=_extract_optional_str(metadata, "title", rel_path=rel_path, diagnostics=diagnostics),
        duration=_extract_optional_str(
            metadata, "duration", rel_path=rel_path, diagnostics=diagnostics
        ),
        summary=_extract_optional_str(
            metadata, "summary", rel_path=rel_path, diagnostics=diagnostics
        ),
        metadata=metadata,
        raw_markdown=body,
        html=rendered.html,
        toc=rendered.toc,
        diagnostics=tuple(diagnostics),
    )


def parse_solution(path: Path, course_root: Path) -> SolutionDocument:
    """Parse a ``solution`` Markdown document confined to ``course_root``."""
    rel_path, metadata, body, rendered = _load_and_render(path, course_root)
    diagnostics: list[Diagnostic] = []
    return SolutionDocument(
        title=_extract_optional_str(metadata, "title", rel_path=rel_path, diagnostics=diagnostics),
        duration=_extract_optional_str(
            metadata, "duration", rel_path=rel_path, diagnostics=diagnostics
        ),
        summary=_extract_optional_str(
            metadata, "summary", rel_path=rel_path, diagnostics=diagnostics
        ),
        metadata=metadata,
        raw_markdown=body,
        html=rendered.html,
        toc=rendered.toc,
        diagnostics=tuple(diagnostics),
    )


def parse_page(path: Path, course_root: Path) -> PageDocument:
    """Parse a ``page`` Markdown document confined to ``course_root``."""
    rel_path, metadata, body, rendered = _load_and_render(path, course_root)
    diagnostics: list[Diagnostic] = []
    return PageDocument(
        title=_extract_optional_str(metadata, "title", rel_path=rel_path, diagnostics=diagnostics),
        description=_extract_optional_str(
            metadata, "description", rel_path=rel_path, diagnostics=diagnostics
        ),
        metadata=metadata,
        raw_markdown=body,
        html=rendered.html,
        toc=rendered.toc,
        diagnostics=tuple(diagnostics),
    )
