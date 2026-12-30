"""Shared diagnostic and typed Markdown document models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from polymd.markdown.renderer import TocEntry

DiagnosticSeverity = Literal["error", "warning"]


@dataclass(frozen=True)
class Diagnostic:
    """Structured warning or error emitted during document parsing/validation."""

    severity: DiagnosticSeverity
    code: str
    message: str
    path: str | None = None
    line: int | None = None


@dataclass(frozen=True)
class LessonDocument:
    """Parsed ``lesson`` Markdown document."""

    title: str | None
    duration: str | None
    summary: str | None
    metadata: dict[str, Any]
    raw_markdown: str
    html: str
    toc: tuple[TocEntry, ...]
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True)
class SolutionDocument:
    """Parsed ``solution`` Markdown document."""

    title: str | None
    duration: str | None
    summary: str | None
    metadata: dict[str, Any]
    raw_markdown: str
    html: str
    toc: tuple[TocEntry, ...]
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True)
class PageDocument:
    """Parsed ``page`` Markdown document."""

    title: str | None
    description: str | None
    metadata: dict[str, Any]
    raw_markdown: str
    html: str
    toc: tuple[TocEntry, ...]
    diagnostics: tuple[Diagnostic, ...]
