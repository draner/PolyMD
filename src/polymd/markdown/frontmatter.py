"""Safe YAML frontmatter splitter supporting LF, CRLF, and CR line endings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import yaml

from polymd.markdown.exceptions import FrontmatterError


@dataclass(frozen=True)
class ParsedFrontmatter:
    """Result of splitting optional YAML frontmatter from a Markdown document."""

    metadata: dict[str, Any]
    body: str


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def split_frontmatter(text: str, *, source: str = "<string>") -> ParsedFrontmatter:
    """Split optional leading YAML frontmatter delimited by ``---`` lines.

    - Normalizes CRLF and CR line endings to LF.
    - Strips a leading UTF-8 BOM if present.
    - Returns ``metadata={}`` when no leading frontmatter block exists or when
      the block is empty (``---\\n---``).
    - Loads YAML strictly with ``yaml.safe_load``.
    - Raises ``FrontmatterError`` on unclosed frontmatter, invalid YAML syntax,
      unsafe YAML tags, or non-mapping roots (e.g., lists or scalars).
    """
    normalized = _normalize_newlines(text.removeprefix("\ufeff"))
    lines = normalized.split("\n")

    if not lines or lines[0].rstrip(" \t") != "---":
        return ParsedFrontmatter(metadata={}, body=normalized)

    closing_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].rstrip(" \t") == "---":
            closing_idx = idx
            break

    if closing_idx is None:
        raise FrontmatterError(f"{source}: unclosed YAML frontmatter delimiter '---'.")

    raw_yaml = "\n".join(lines[1:closing_idx])
    body = "\n".join(lines[closing_idx + 1 :])

    if not raw_yaml.strip():
        return ParsedFrontmatter(metadata={}, body=body)

    try:
        loaded = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        raise FrontmatterError(f"{source}: invalid YAML frontmatter: {exc}") from exc

    if loaded is None:
        return ParsedFrontmatter(metadata={}, body=body)

    if not isinstance(loaded, dict):
        raise FrontmatterError(
            f"{source}: YAML frontmatter root must be a mapping, got {type(loaded).__name__}."
        )

    return ParsedFrontmatter(metadata=loaded, body=body)
