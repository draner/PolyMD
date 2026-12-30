"""Shared diagnostic and typed Markdown document models."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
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
    hint: str | None = None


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


@dataclass(frozen=True)
class SlidesDocument:
    """Parsed ``slides`` (Marp) deck metadata and artifact availability."""

    source_path: Path | None
    html_path: Path | None
    pdf_path: Path | None
    has_source: bool
    has_html: bool
    has_pdf: bool
    marp: bool
    theme: str | None
    paginate: bool | None
    size: str | None
    header: str | None
    footer: str | None
    metadata: dict[str, Any]
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True)
class LabCommand:
    """Structured terminal command declared in ``lab`` frontmatter."""

    label: str
    command: str


@dataclass(frozen=True)
class LabDownload:
    """Structured downloadable file or directory declared in ``lab`` frontmatter."""

    label: str
    path: str
    archive: bool = False
    resolved_path: Path | None = None
    exists: bool = True


@dataclass(frozen=True)
class LabDocument:
    """Parsed ``lab`` Markdown document."""

    title: str | None
    commands: tuple[LabCommand, ...]
    downloads: tuple[LabDownload, ...]
    metadata: dict[str, Any]
    raw_markdown: str
    html: str
    toc: tuple[TocEntry, ...]
    diagnostics: tuple[Diagnostic, ...]
