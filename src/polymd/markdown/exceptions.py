"""Exception hierarchy for Markdown parsing and frontmatter validation."""

from __future__ import annotations


class MarkdownError(Exception):
    """Base error for Markdown rendering and document parsing failures."""


class FrontmatterError(MarkdownError):
    """Raised when YAML frontmatter is unclosed, malformed, or not a mapping."""


class DocumentParseError(MarkdownError):
    """Raised when a typed Markdown document fails strict parsing."""
