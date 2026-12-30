"""Relative path validation and symlink-safe filesystem confinement helpers."""

from __future__ import annotations

import re
from pathlib import Path

from polymd.config.exceptions import PathTraversalError

_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:")


def validate_relative_path(raw: str) -> str:
    """Validate a declared relative POSIX/OS path string at schema time.

    Rejects empty/whitespace strings, absolute paths (POSIX ``/`` or Windows
    drive/UNC), null bytes, and any ``..`` path segment. Returns the stripped
    string normalized with forward slashes (``/``). Allows ``.`` (e.g., for
    ``GitCourseSource.subdir``).
    """
    if "\x00" in raw:
        raise ValueError("Path must not contain null bytes.")

    stripped = raw.strip()
    if not stripped:
        raise ValueError("Path must not be empty or whitespace-only.")

    if stripped.startswith(("/", "\\")) or _WINDOWS_DRIVE_RE.match(stripped):
        raise ValueError(f"Path must be relative, got absolute path: {stripped!r}")

    normalized = stripped.replace("\\", "/")
    if ".." in normalized.split("/"):
        raise ValueError(f"Path must not contain parent traversal segments ('..'): {stripped!r}")

    return normalized


def resolve_safe_path(
    base_dir: Path,
    candidate: str | Path,
    *,
    must_exist: bool = False,
) -> Path:
    """Resolve ``candidate`` relative to ``base_dir`` and enforce containment.

    Rejects null bytes, absolute paths (POSIX, Windows drive, or UNC), any
    ``..`` traversal segment, and symlinks resolving outside ``base_dir``.

    Raises:
        PathTraversalError: If ``candidate`` violates containment rules.
        FileNotFoundError: If ``must_exist`` is True and the resolved path does not exist.
    """
    raw = str(candidate)
    if Path(candidate).is_absolute():
        raise PathTraversalError(f"Candidate path must be relative: {raw!r}")

    try:
        normalized = validate_relative_path(raw)
    except ValueError as exc:
        raise PathTraversalError(str(exc)) from exc

    root = base_dir.resolve()
    target = (root / normalized).resolve()

    if target != root and not target.is_relative_to(root):
        raise PathTraversalError(
            f"Candidate path {raw!r} resolves outside trusted root {str(root)!r}."
        )

    if must_exist and not target.exists():
        raise FileNotFoundError(f"Resolved path does not exist: {target}")

    return target
