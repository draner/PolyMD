"""Offline relative Markdown link and local image linter."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote

from polymd.config import PathTraversalError, resolve_safe_path
from polymd.markdown.models import Diagnostic

_FENCE_OPEN_RE = re.compile(r"^([ \t]{0,3})(`{3,}|~{3,})([^\n]*)$")
_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:")
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_FRONTMATTER_DELIM_RE = re.compile(r"^---[ \t]*$")


def _mask_frontmatter_and_code(text: str) -> str:
    """Replace YAML frontmatter, fenced code blocks, and inline code spans with spaces.

    Preserves every newline character so character offsets map to exact 1-based
    line numbers in the original document.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    out: list[str] = []
    idx = 0
    total = len(lines)

    # Skip leading YAML frontmatter block if properly closed.
    if total >= 2 and _FRONTMATTER_DELIM_RE.match(lines[0]):
        close_idx: int | None = None
        for probe in range(1, total):
            if _FRONTMATTER_DELIM_RE.match(lines[probe]) or re.match(
                r"^\.\.\.[ \t]*$", lines[probe]
            ):
                close_idx = probe
                break
        if close_idx is not None:
            for fm_idx in range(close_idx + 1):
                out.append(" " * len(lines[fm_idx]))
            idx = close_idx + 1

    # Skip fenced code blocks (``` or ~~~).
    while idx < total:
        line = lines[idx]
        match = _FENCE_OPEN_RE.match(line)
        if not match:
            out.append(line)
            idx += 1
            continue

        fence_seq = match.group(2)
        fence_char = fence_seq[0]
        fence_len = len(fence_seq)
        close_re = re.compile(rf"^[ \t]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$")

        out.append(" " * len(line))
        idx += 1
        while idx < total:
            current = lines[idx]
            out.append(" " * len(current))
            idx += 1
            if close_re.match(current):
                break

    without_fences = "\n".join(out)

    # Mask inline code spans per CommonMark matching backtick-run length.
    chars = list(without_fences)
    pos = 0
    length = len(without_fences)
    while pos < length:
        if without_fences[pos] != "`":
            pos += 1
            continue
        tick_end = pos
        while tick_end < length and without_fences[tick_end] == "`":
            tick_end += 1
        tick_len = tick_end - pos

        # Search for a matching backtick run of exact length `tick_len`.
        search = tick_end
        found_close: int | None = None
        while search < length:
            next_tick = without_fences.find("`", search)
            if next_tick == -1:
                break
            close_end = next_tick
            while close_end < length and without_fences[close_end] == "`":
                close_end += 1
            if close_end - next_tick == tick_len:
                found_close = close_end
                break
            search = close_end

        if found_close is None:
            pos = tick_end
            continue

        for k in range(pos, found_close):
            if chars[k] != "\n":
                chars[k] = " "
        pos = found_close

    return "".join(chars)


def _is_escaped(text: str, index: int) -> bool:
    backslashes = 0
    probe = index - 1
    while probe >= 0 and text[probe] == "\\":
        backslashes += 1
        probe -= 1
    return (backslashes % 2) == 1


def _parse_destination(text: str, open_paren: int) -> str | None:
    """Parse an inline Markdown link destination starting at ``open_paren``."""
    length = len(text)
    pos = open_paren + 1
    while pos < length and text[pos] in (" ", "\t"):
        pos += 1
    if pos >= length or text[pos] == "\n":
        return None

    if text[pos] == "<":
        end_angle = text.find(">", pos + 1)
        newline_pos = text.find("\n", pos + 1)
        if end_angle == -1 or (newline_pos != -1 and newline_pos < end_angle):
            return None
        dest = text[pos + 1 : end_angle]
        pos = end_angle + 1
    else:
        start = pos
        paren_depth = 0
        while pos < length:
            ch = text[pos]
            if ch in (" ", "\t", "\n"):
                break
            if ch == "(":
                paren_depth += 1
            elif ch == ")":
                if paren_depth == 0:
                    break
                paren_depth -= 1
            pos += 1
        dest = text[start:pos]

    while pos < length and text[pos] in (" ", "\t"):
        pos += 1

    # Skip optional quoted title ("..." or '...').
    if pos < length and text[pos] in ('"', "'"):
        quote = text[pos]
        pos += 1
        while pos < length and text[pos] != "\n":
            if text[pos] == quote and not _is_escaped(text, pos):
                pos += 1
                break
            pos += 1
        while pos < length and text[pos] in (" ", "\t"):
            pos += 1

    if pos < length and text[pos] == ")":
        return dest
    return None


def _extract_inline_links(masked_text: str) -> list[tuple[bool, str, int]]:
    """Return ``(is_image, raw_destination, line_number)`` tuples from masked Markdown."""
    results: list[tuple[bool, str, int]] = []
    length = len(masked_text)
    pos = 0
    line_no = 1

    while pos < length:
        ch = masked_text[pos]
        if ch == "\n":
            line_no += 1
            pos += 1
            continue

        if ch != "[" or _is_escaped(masked_text, pos):
            pos += 1
            continue

        is_image = pos > 0 and masked_text[pos - 1] == "!" and not _is_escaped(masked_text, pos - 1)

        # Find matching closing ']' allowing nested brackets (e.g., [![alt](img)](url)).
        depth = 1
        probe = pos + 1
        matched_close = -1
        while probe < length:
            cur = masked_text[probe]
            if cur == "\n":
                # Do not match across blank lines.
                if probe + 1 < length and masked_text[probe + 1] == "\n":
                    break
            elif cur == "[" and not _is_escaped(masked_text, probe):
                depth += 1
            elif cur == "]" and not _is_escaped(masked_text, probe):
                depth -= 1
                if depth == 0:
                    matched_close = probe
                    break
            probe += 1

        if matched_close != -1 and matched_close + 1 < length and masked_text[matched_close + 1] == "(":
            dest = _parse_destination(masked_text, matched_close + 1)
            if dest is not None:
                results.append((is_image, dest, line_no))

        pos += 1

    return results


def _format_rel_suggestion(target_dir: Path, cleaned_rel: str, course_root: Path) -> str:
    candidate = target_dir / cleaned_rel
    try:
        rel = candidate.resolve().relative_to(course_root.resolve())
        return rel.as_posix()
    except ValueError:
        return cleaned_rel


def check_markdown_links(
    markdown_text: str,
    *,
    doc_path: Path,
    course_root: Path,
    display_path: str,
) -> list[Diagnostic]:
    """Validate relative Markdown links and local image references offline.

    Skips YAML frontmatter, fenced code blocks (`` ``` `` / ``~~~``), inline
    code spans, pure ``#anchor`` / ``?query`` references, and external URI
    schemes (``http://``, ``https://``, ``mailto:``, ``tel:``, ``data:``, etc.).
    """
    masked = _mask_frontmatter_and_code(markdown_text)
    root = course_root.resolve()
    doc_dir = doc_path.resolve().parent
    diagnostics: list[Diagnostic] = []

    for is_image, raw_dest, line_no in _extract_inline_links(masked):
        stripped = raw_dest.strip()
        if not stripped or stripped.startswith("#"):
            continue

        # Ignore external schemes, but do NOT confuse Windows drive letters (C:\...) for schemes.
        if not _WINDOWS_DRIVE_RE.match(stripped) and _SCHEME_RE.match(stripped):
            continue

        without_fragment = stripped.split("#", 1)[0].split("?", 1)[0]
        unquoted = unquote(without_fragment)
        if not unquoted:
            continue

        kind_label = "image" if is_image else "link"

        if "\x00" in unquoted:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="path_traversal",
                    message=f"Local {kind_label} target contains a null byte: {stripped}",
                    path=display_path,
                    line=line_no,
                    hint="Remove invalid characters and use a relative path inside the course root.",
                )
            )
            continue

        if unquoted.startswith(("/", "\\")) or _WINDOWS_DRIVE_RE.match(unquoted):
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="path_traversal",
                    message=f"Local {kind_label} target must be relative to the document: {stripped}",
                    path=display_path,
                    line=line_no,
                    hint="Replace the absolute path with a relative path inside the course directory.",
                )
            )
            continue

        normalized_rel = unquoted.replace("\\", "/")
        resolved_candidate = (doc_dir / normalized_rel).resolve()

        if resolved_candidate != root and not resolved_candidate.is_relative_to(root):
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="path_traversal",
                    message=f"Local {kind_label} target escapes the course root: {stripped}",
                    path=display_path,
                    line=line_no,
                    hint=(
                        "Keep linked files and symlinks inside the course directory, "
                        "or use an external https:// URL."
                    ),
                )
            )
            continue

        try:
            rel_to_root = resolved_candidate.relative_to(root)
            confined = resolve_safe_path(root, rel_to_root, must_exist=False)
        except PathTraversalError as exc:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="path_traversal",
                    message=str(exc),
                    path=display_path,
                    line=line_no,
                    hint="Keep linked files and symlinks inside the course directory.",
                )
            )
            continue

        suggested = _format_rel_suggestion(doc_dir, normalized_rel, root)
        if is_image:
            if not confined.exists() or not confined.is_file():
                diagnostics.append(
                    Diagnostic(
                        severity="error",
                        code="broken_image",
                        message=f"Broken local image target: {stripped}",
                        path=display_path,
                        line=line_no,
                        hint=(
                            f"Add the image file at '{suggested}' "
                            f"or update the image path in '{display_path}'."
                        ),
                    )
                )
        elif not confined.exists():
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="broken_link",
                    message=f"Broken relative link target: {stripped}",
                    path=display_path,
                    line=line_no,
                    hint=(
                        f"Create '{suggested}' or fix the relative link target "
                        f"in '{display_path}'."
                    ),
                )
            )

    return diagnostics
