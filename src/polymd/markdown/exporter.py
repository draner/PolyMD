"""Standalone Markdown exporter with course-root-confined Base64 image embedding."""

from __future__ import annotations

import base64
import re
import secrets
from pathlib import Path
from urllib.parse import unquote

from polymd.config import PathTraversalError, resolve_safe_path

_IMAGE_MIME_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}

_FENCE_OPEN_RE = re.compile(r"^([ \t]{0,3})(`{3,}|~{3,})([^\n]*)$")
_INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.DOTALL)
_IMAGE_LINK_RE = re.compile(
    r"!\[(?P<alt>[^\]]*)\]\("
    r"(?P<ws_lead>\s*)"
    r"(?:<(?P<angle_dest>[^>\n]+)>|(?P<bare_dest>[^\s)\n]+))"
    r"(?P<title>(?:\s+(?:\"[^\"]*\"|'[^']*'))?)"
    r"(?P<ws_trail>\s*)"
    r"\)"
)
_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:")
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def confine_path_to_course(path: Path, course_root: Path, *, must_exist: bool = True) -> Path:
    """Resolve ``path`` (relative or absolute) and enforce containment in ``course_root``.

    Delegates final containment and existence verification to ``polymd.config.resolve_safe_path``.
    """
    root = course_root.resolve()
    if path.is_absolute():
        resolved = path.resolve()
        if resolved != root and not resolved.is_relative_to(root):
            raise PathTraversalError(
                f"Document path {str(path)!r} resolves outside course root {str(root)!r}."
            )
        rel = resolved.relative_to(root)
        return resolve_safe_path(root, rel, must_exist=must_exist)

    return resolve_safe_path(root, path, must_exist=must_exist)


def _resolve_local_image_path(raw_dest: str, *, doc_dir: Path, course_root: Path) -> Path:
    cleaned = raw_dest.split("#", 1)[0].split("?", 1)[0]
    unquoted = unquote(cleaned)

    if "\x00" in unquoted:
        raise PathTraversalError(f"Image path contains null byte: {raw_dest!r}")

    if unquoted.startswith(("/", "\\")) or _WINDOWS_DRIVE_RE.match(unquoted):
        raise PathTraversalError(f"Image path must be relative: {raw_dest!r}")

    scheme_match = _SCHEME_RE.match(unquoted)
    if scheme_match:
        raise PathTraversalError(f"Unsupported URI scheme in image path: {raw_dest!r}")

    if Path(unquoted).is_absolute():
        raise PathTraversalError(f"Image path must be relative: {raw_dest!r}")

    root = course_root.resolve()
    resolved_doc_dir = doc_dir.resolve()
    candidate = (resolved_doc_dir / unquoted).resolve()

    if candidate != root and not candidate.is_relative_to(root):
        raise PathTraversalError(
            f"Image path {raw_dest!r} resolves outside course root {str(root)!r}."
        )

    rel_to_root = candidate.relative_to(root)
    return resolve_safe_path(root, rel_to_root)


def _protect_code_regions(text: str, prefix: str, store: dict[str, str]) -> str:
    lines = text.split("\n")
    out: list[str] = []
    idx = 0
    total = len(lines)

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

        raw_lines = [line]
        idx += 1
        while idx < total:
            current = lines[idx]
            raw_lines.append(current)
            if close_re.match(current):
                idx += 1
                break
            idx += 1

        token = f"{prefix}{len(store)}END"
        store[token] = "\n".join(raw_lines)
        out.append(token)

    without_fences = "\n".join(out)

    def _replace_inline(m: re.Match[str]) -> str:
        token = f"{prefix}{len(store)}END"
        store[token] = m.group(0)
        return token

    return _INLINE_CODE_RE.sub(_replace_inline, without_fences)


def embed_local_images_base64(
    markdown_text: str,
    *,
    doc_dir: Path,
    course_root: Path,
) -> str:
    """Embed relative local raster/SVG images outside code blocks as Base64 Data URIs.

    - Leaves ``http://``, ``https://``, and ``data:`` URIs untouched.
    - Leaves missing local images and non-image extensions untouched.
    - Resolves local paths relative to ``doc_dir`` and strictly confines them
      inside ``course_root`` using ``resolve_safe_path`` (raises
      ``PathTraversalError`` on traversal or symlink escapes).
    """
    prefix = f"POLYMDEXP{secrets.token_hex(6)}K"
    store: dict[str, str] = {}
    protected = _protect_code_regions(markdown_text, prefix, store)

    def _replace_image(match: re.Match[str]) -> str:
        raw_dest = match.group("angle_dest") or match.group("bare_dest") or ""
        lowered = raw_dest.strip().lower()
        if lowered.startswith(("http://", "https://", "data:")):
            return match.group(0)

        target = _resolve_local_image_path(
            raw_dest.strip(),
            doc_dir=doc_dir,
            course_root=course_root,
        )
        mime_type = _IMAGE_MIME_TYPES.get(target.suffix.lower())
        if mime_type is None or not target.is_file():
            return match.group(0)

        encoded = base64.b64encode(target.read_bytes()).decode("ascii")
        alt = match.group("alt")
        ws_lead = match.group("ws_lead")
        title = match.group("title")
        ws_trail = match.group("ws_trail")
        return f"![{alt}]({ws_lead}data:{mime_type};base64,{encoded}{title}{ws_trail})"

    embedded = _IMAGE_LINK_RE.sub(_replace_image, protected)
    for token, original in store.items():
        embedded = embedded.replace(token, original)
    return embedded


def export_standalone_markdown(doc_path: Path, course_root: Path) -> str:
    """Read a UTF-8 Markdown file confined to ``course_root`` with Base64-embedded images."""
    safe_doc = confine_path_to_course(doc_path, course_root, must_exist=True)
    text = safe_doc.read_text(encoding="utf-8")
    return embed_local_images_base64(text, doc_dir=safe_doc.parent, course_root=course_root)
