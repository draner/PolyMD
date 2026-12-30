"""Typed parsers for ``lesson``, ``solution``, and ``page`` Markdown documents."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from polymd.config import SlidesConfig, resolve_safe_path
from polymd.markdown.exporter import confine_path_to_course
from polymd.markdown.frontmatter import split_frontmatter
from polymd.markdown.models import (
    Diagnostic,
    LabCommand,
    LabDocument,
    LabDownload,
    LessonDocument,
    PageDocument,
    SlidesDocument,
    SolutionDocument,
)
from polymd.markdown.renderer import RenderedMarkdown, RenderLabels, render_markdown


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
    *,
    render_labels: RenderLabels | None = None,
) -> tuple[str, dict[str, Any], str, RenderedMarkdown]:
    safe_path = confine_path_to_course(path, course_root, must_exist=True)
    rel_path = safe_path.relative_to(course_root.resolve()).as_posix()
    raw_text = safe_path.read_text(encoding="utf-8")
    parsed = split_frontmatter(raw_text, source=rel_path)
    rendered = render_markdown(parsed.body, labels=render_labels)
    return rel_path, parsed.metadata, parsed.body, rendered


def parse_lesson(
    path: Path,
    course_root: Path,
    *,
    render_labels: RenderLabels | None = None,
) -> LessonDocument:
    """Parse a ``lesson`` Markdown document confined to ``course_root``."""
    rel_path, metadata, body, rendered = _load_and_render(
        path, course_root, render_labels=render_labels
    )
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


def parse_solution(
    path: Path,
    course_root: Path,
    *,
    render_labels: RenderLabels | None = None,
) -> SolutionDocument:
    """Parse a ``solution`` Markdown document confined to ``course_root``."""
    rel_path, metadata, body, rendered = _load_and_render(
        path, course_root, render_labels=render_labels
    )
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


_UNQUOTED_SIZE_RATIO_RE = re.compile(r"^size[ \t]*:[ \t]*(\d+:\d+)[ \t]*(?:#.*)?$")


def _normalize_marp_size(
    raw_text: str,
    metadata: dict[str, Any],
    *,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> str | None:
    value = metadata.get("size")
    if isinstance(value, int) and not isinstance(value, bool):
        normalized = raw_text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        lines = normalized.split("\n")
        if lines and lines[0].rstrip(" \t") == "---":
            for line in lines[1:]:
                if line.rstrip(" \t") == "---":
                    break
                match = _UNQUOTED_SIZE_RATIO_RE.match(line.strip())
                if match:
                    ratio = match.group(1)
                    metadata["size"] = ratio
                    return ratio
    return _extract_optional_str(metadata, "size", rel_path=rel_path, diagnostics=diagnostics)


def _extract_optional_bool(
    metadata: dict[str, Any],
    key: str,
    *,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> bool | None:
    if key not in metadata or metadata[key] is None:
        return None
    value = metadata[key]
    if isinstance(value, bool):
        return value
    diagnostics.append(
        Diagnostic(
            severity="warning",
            code="invalid_frontmatter_field",
            message=f"Frontmatter field '{key}' should be a boolean, got {type(value).__name__}.",
            path=rel_path,
        )
    )
    return None


def parse_slides(slides_config: SlidesConfig, course_root: Path) -> SlidesDocument:
    """Parse Marp slide deck metadata and resolve precompiled artifact availability."""
    root = course_root.resolve()
    source_path = (
        resolve_safe_path(root, slides_config.source)
        if slides_config.source is not None
        else None
    )
    html_path = (
        resolve_safe_path(root, slides_config.html)
        if slides_config.html is not None
        else None
    )
    pdf_path = (
        resolve_safe_path(root, slides_config.pdf)
        if slides_config.pdf is not None
        else None
    )

    has_source = source_path.is_file() if source_path is not None else False
    has_html = html_path.is_file() if html_path is not None else False
    has_pdf = pdf_path.is_file() if pdf_path is not None else False

    diagnostics: list[Diagnostic] = []
    metadata: dict[str, Any] = {}
    marp = False
    theme: str | None = None
    paginate: bool | None = None
    size: str | None = None
    header: str | None = None
    footer: str | None = None

    if source_path is not None:
        if has_source:
            rel_source = source_path.relative_to(root).as_posix()
            raw_text = source_path.read_text(encoding="utf-8")
            parsed = split_frontmatter(raw_text, source=rel_source)
            metadata = parsed.metadata
            marp_val = _extract_optional_bool(
                metadata, "marp", rel_path=rel_source, diagnostics=diagnostics
            )
            marp = bool(marp_val) if marp_val is not None else False
            theme = _extract_optional_str(
                metadata, "theme", rel_path=rel_source, diagnostics=diagnostics
            )
            paginate = _extract_optional_bool(
                metadata, "paginate", rel_path=rel_source, diagnostics=diagnostics
            )
            size = _normalize_marp_size(
                raw_text, metadata, rel_path=rel_source, diagnostics=diagnostics
            )
            header = _extract_optional_str(
                metadata, "header", rel_path=rel_source, diagnostics=diagnostics
            )
            footer = _extract_optional_str(
                metadata, "footer", rel_path=rel_source, diagnostics=diagnostics
            )
        else:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="missing_slide_source",
                    message=f"Declared slide source file does not exist: {slides_config.source}",
                    path=source_path.relative_to(root).as_posix(),
                )
            )

    if html_path is not None and not has_html:
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="missing_slide_html",
                message=f"Declared slide HTML file does not exist: {slides_config.html}",
                path=html_path.relative_to(root).as_posix(),
            )
        )

    if pdf_path is not None and not has_pdf:
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="missing_slide_pdf",
                message=f"Declared slide PDF file does not exist: {slides_config.pdf}",
                path=pdf_path.relative_to(root).as_posix(),
            )
        )

    if has_source and not has_html and not has_pdf and source_path is not None:
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="uncompiled_slides",
                message="Slide source has no compiled HTML or PDF artifact yet.",
                path=source_path.relative_to(root).as_posix(),
            )
        )

    return SlidesDocument(
        source_path=source_path,
        html_path=html_path,
        pdf_path=pdf_path,
        has_source=has_source,
        has_html=has_html,
        has_pdf=has_pdf,
        marp=marp,
        theme=theme,
        paginate=paginate,
        size=size,
        header=header,
        footer=footer,
        metadata=metadata,
        diagnostics=tuple(diagnostics),
    )


def _extract_lab_commands(
    metadata: dict[str, Any],
    *,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> tuple[LabCommand, ...]:
    raw_commands = metadata.get("commands")
    if raw_commands is None:
        return ()
    if not isinstance(raw_commands, list):
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="invalid_frontmatter_field",
                message=(
                    f"Frontmatter field 'commands' should be a list, "
                    f"got {type(raw_commands).__name__}."
                ),
                path=rel_path,
            )
        )
        return ()

    commands: list[LabCommand] = []
    for idx, entry in enumerate(raw_commands):
        if not isinstance(entry, dict):
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="invalid_lab_command",
                    message=f"Lab command entry #{idx + 1} must be a mapping.",
                    path=rel_path,
                )
            )
            continue
        label = entry.get("label")
        command = entry.get("command")
        if (
            not isinstance(label, str)
            or not label.strip()
            or not isinstance(command, str)
            or not command.strip()
        ):
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="invalid_lab_command",
                    message=f"Lab command entry #{idx + 1} requires non-empty string 'label' and 'command'.",
                    path=rel_path,
                )
            )
            continue
        commands.append(LabCommand(label=label.strip(), command=command.strip()))
    return tuple(commands)


def _extract_lab_downloads(
    metadata: dict[str, Any],
    *,
    course_root: Path,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> tuple[LabDownload, ...]:
    raw_downloads = metadata.get("downloads")
    if raw_downloads is None:
        return ()
    if not isinstance(raw_downloads, list):
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="invalid_frontmatter_field",
                message=(
                    f"Frontmatter field 'downloads' should be a list, "
                    f"got {type(raw_downloads).__name__}."
                ),
                path=rel_path,
            )
        )
        return ()

    downloads: list[LabDownload] = []
    for idx, entry in enumerate(raw_downloads):
        if not isinstance(entry, dict):
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="invalid_lab_download",
                    message=f"Lab download entry #{idx + 1} must be a mapping.",
                    path=rel_path,
                )
            )
            continue
        label = entry.get("label")
        raw_dl_path = entry.get("path")
        if (
            not isinstance(label, str)
            or not label.strip()
            or not isinstance(raw_dl_path, str)
            or not raw_dl_path.strip()
        ):
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="invalid_lab_download",
                    message=f"Lab download entry #{idx + 1} requires non-empty string 'label' and 'path'.",
                    path=rel_path,
                )
            )
            continue

        resolved = resolve_safe_path(course_root, raw_dl_path)
        raw_archive = entry.get("archive", False)
        if isinstance(raw_archive, bool):
            archive = raw_archive
        else:
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="invalid_lab_download",
                    message=(
                        f"Lab download entry #{idx + 1} field 'archive' should be a boolean, "
                        f"got {type(raw_archive).__name__}."
                    ),
                    path=rel_path,
                )
            )
            archive = False

        exists = resolved.exists()
        normalized_path = raw_dl_path.strip().replace("\\", "/")
        if not exists:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="missing_lab_download",
                    message=f"Declared lab download path does not exist: {normalized_path}",
                    path=normalized_path,
                )
            )
        downloads.append(
            LabDownload(
                label=label.strip(),
                path=normalized_path,
                archive=archive,
                resolved_path=resolved,
                exists=exists,
            )
        )
    return tuple(downloads)


def parse_lab(
    path: Path,
    course_root: Path,
    *,
    render_labels: RenderLabels | None = None,
) -> LabDocument:
    """Parse a ``lab`` Markdown document with validated commands and downloads."""
    rel_path, metadata, body, rendered = _load_and_render(
        path, course_root, render_labels=render_labels
    )
    diagnostics: list[Diagnostic] = []
    title = _extract_optional_str(metadata, "title", rel_path=rel_path, diagnostics=diagnostics)
    commands = _extract_lab_commands(metadata, rel_path=rel_path, diagnostics=diagnostics)
    downloads = _extract_lab_downloads(
        metadata,
        course_root=course_root,
        rel_path=rel_path,
        diagnostics=diagnostics,
    )
    return LabDocument(
        title=title,
        commands=commands,
        downloads=downloads,
        metadata=metadata,
        raw_markdown=body,
        html=rendered.html,
        toc=rendered.toc,
        diagnostics=tuple(diagnostics),
    )


def parse_page(
    path: Path,
    course_root: Path,
    *,
    render_labels: RenderLabels | None = None,
) -> PageDocument:
    """Parse a ``page`` Markdown document confined to ``course_root``."""
    rel_path, metadata, body, rendered = _load_and_render(
        path, course_root, render_labels=render_labels
    )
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
