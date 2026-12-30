"""Typed parser and accent-folded search for ``collection`` Markdown directories."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from polymd.markdown.exceptions import DocumentParseError
from polymd.markdown.exporter import confine_path_to_course
from polymd.markdown.frontmatter import split_frontmatter
from polymd.markdown.models import Diagnostic
from polymd.markdown.renderer import RenderLabels, render_markdown


@dataclass(frozen=True)
class CollectionItem:
    """Single Markdown item inside a ``collection`` directory."""

    id: str
    title: str
    category: str
    tags: tuple[str, ...]
    summary: str
    metadata: dict[str, str]
    filename: str
    rel_path: str
    raw_markdown: str
    html: str


@dataclass(frozen=True)
class CollectionDocument:
    """Parsed ``collection`` directory with normalized facets and diagnostics."""

    items: tuple[CollectionItem, ...]
    categories: tuple[str, ...]
    tags: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...]


def _scalar_to_str(value: Any) -> str | None:
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        text = str(value).strip()
        return text or None
    return None


def _extract_required_field(
    metadata: dict[str, Any],
    key: str,
    *,
    fallback: str,
    rel_path: str,
    strict: bool,
    diagnostics: list[Diagnostic],
) -> str:
    raw = metadata.get(key)
    value = _scalar_to_str(raw) if raw is not None else None
    if value is not None:
        return value

    severity: Literal["error", "warning"] = "error" if strict else "warning"
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        code = f"missing_collection_{key}"
        message = f"Collection item is missing required frontmatter field '{key}'; falling back to '{fallback}'."
    else:
        code = "invalid_frontmatter_field"
        message = (
            f"Collection frontmatter field '{key}' should be a scalar string, "
            f"got {type(raw).__name__}; falling back to '{fallback}'."
        )
    diagnostics.append(Diagnostic(severity=severity, code=code, message=message, path=rel_path))
    return fallback


def _extract_optional_str(
    metadata: dict[str, Any],
    key: str,
    *,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> str:
    if key not in metadata or metadata[key] is None:
        return ""
    value = _scalar_to_str(metadata[key])
    if value is None and not (isinstance(metadata[key], str) and not metadata[key].strip()):
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="invalid_frontmatter_field",
                message=(
                    f"Collection frontmatter field '{key}' should be a scalar string, "
                    f"got {type(metadata[key]).__name__}."
                ),
                path=rel_path,
            )
        )
        return ""
    return value or ""


def _extract_tags(
    metadata: dict[str, Any],
    *,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> tuple[str, ...]:
    if "tags" not in metadata or metadata["tags"] is None:
        return ()
    raw_tags = metadata["tags"]
    if not isinstance(raw_tags, list):
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="invalid_frontmatter_field",
                message=f"Collection frontmatter field 'tags' should be a list, got {type(raw_tags).__name__}.",
                path=rel_path,
            )
        )
        return ()

    seen: set[str] = set()
    cleaned: list[str] = []
    for entry in raw_tags:
        tag = _scalar_to_str(entry)
        if tag is None:
            continue
        if tag not in seen:
            seen.add(tag)
            cleaned.append(tag)
    return tuple(cleaned)


def _extract_metadata_map(
    metadata: dict[str, Any],
    *,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> dict[str, str]:
    if "metadata" not in metadata or metadata["metadata"] is None:
        return {}
    raw_meta = metadata["metadata"]
    if not isinstance(raw_meta, dict):
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="invalid_frontmatter_field",
                message=(
                    f"Collection frontmatter field 'metadata' should be a mapping, "
                    f"got {type(raw_meta).__name__}."
                ),
                path=rel_path,
            )
        )
        return {}

    result: dict[str, str] = {}
    for key, val in raw_meta.items():
        if val is None:
            continue
        key_str = str(key).strip()
        if not key_str:
            continue
        if isinstance(val, bool):
            result[key_str] = str(val).lower()
        elif isinstance(val, (str, int, float)):
            result[key_str] = str(val).strip()
        else:
            result[key_str] = str(val).strip()
    return result


def parse_collection(
    dir_path: Path,
    course_root: Path,
    *,
    strict: bool = False,
    render_labels: RenderLabels | None = None,
) -> CollectionDocument:
    """Parse a ``collection`` directory of Markdown items confined to ``course_root``.

    Excludes ``README.md`` (case-insensitive) by default. In non-strict mode,
    omitted ``id``/``title`` values fall back to the filename stem with a
    ``warning`` diagnostic; in strict mode, ``error`` diagnostics are recorded.
    """
    safe_dir = confine_path_to_course(dir_path, course_root, must_exist=True)
    if not safe_dir.is_dir():
        raise DocumentParseError(f"Collection path is not a directory: {safe_dir}")

    root = course_root.resolve()
    diagnostics: list[Diagnostic] = []
    items: list[CollectionItem] = []

    entries = sorted(safe_dir.iterdir(), key=lambda p: p.name.lower())
    for entry in entries:
        if entry.name.lower() == "readme.md" or entry.suffix.lower() != ".md":
            continue
        safe_file = confine_path_to_course(entry, root, must_exist=True)
        if not safe_file.is_file():
            continue

        rel_path = safe_file.relative_to(root).as_posix()
        raw_text = safe_file.read_text(encoding="utf-8")
        parsed = split_frontmatter(raw_text, source=rel_path)
        meta = parsed.metadata
        stem = safe_file.stem

        item_id = _extract_required_field(
            meta,
            "id",
            fallback=stem,
            rel_path=rel_path,
            strict=strict,
            diagnostics=diagnostics,
        )
        title = _extract_required_field(
            meta,
            "title",
            fallback=stem,
            rel_path=rel_path,
            strict=strict,
            diagnostics=diagnostics,
        )
        category = _extract_optional_str(meta, "category", rel_path=rel_path, diagnostics=diagnostics)
        tags = _extract_tags(meta, rel_path=rel_path, diagnostics=diagnostics)
        summary = _extract_optional_str(meta, "summary", rel_path=rel_path, diagnostics=diagnostics)
        item_meta = _extract_metadata_map(meta, rel_path=rel_path, diagnostics=diagnostics)
        rendered = render_markdown(parsed.body, labels=render_labels)

        items.append(
            CollectionItem(
                id=item_id,
                title=title,
                category=category,
                tags=tags,
                summary=summary,
                metadata=item_meta,
                filename=safe_file.name,
                rel_path=rel_path,
                raw_markdown=parsed.body,
                html=rendered.html,
            )
        )

    categories = tuple(sorted({item.category for item in items if item.category}))
    all_tags = tuple(sorted({tag for item in items for tag in item.tags}))
    return CollectionDocument(
        items=tuple(items),
        categories=categories,
        tags=all_tags,
        diagnostics=tuple(diagnostics),
    )


def _fold_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def _item_searchable_text(item: CollectionItem) -> str:
    parts = [
        item.id,
        item.title,
        item.category,
        *item.tags,
        item.summary,
        *item.metadata.values(),
        item.raw_markdown,
    ]
    return _fold_text(" ".join(parts))


def search_collection(
    collection: CollectionDocument,
    query: str = "",
    *,
    category: str | None = None,
    tag: str | None = None,
) -> list[CollectionItem]:
    """Filter and search collection items with accent-folded multi-token matching.

    - ``query`` matches when every whitespace-separated token appears in the
      folded text across ``id``, ``title``, ``category``, ``tags``, ``summary``,
      ``metadata`` values, and ``raw_markdown``.
    - ``category`` and ``tag`` perform exact trimmed, case-insensitive filtering
      when non-empty.
    """
    tokens = _fold_text(query).split()
    norm_category = category.strip().casefold() if category and category.strip() else None
    norm_tag = tag.strip().casefold() if tag and tag.strip() else None

    matches: list[CollectionItem] = []
    for item in collection.items:
        if norm_category is not None and item.category.strip().casefold() != norm_category:
            continue
        if norm_tag is not None and not any(t.strip().casefold() == norm_tag for t in item.tags):
            continue
        if tokens:
            haystack = _item_searchable_text(item)
            if not all(token in haystack for token in tokens):
                continue
        matches.append(item)
    return matches

