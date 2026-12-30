"""Input validators and proxy-aware client IP extraction helpers."""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping

MIN_STUDENT_NAME_LENGTH = 3
MAX_STUDENT_NAME_LENGTH = 100
_ALLOWED_INTERNAL_PUNCT = frozenset({"-", "'", "’"})


def _is_unicode_letter(ch: str) -> bool:
    return unicodedata.category(ch).startswith("L")


def _is_valid_name_token(token: str) -> bool:
    if not token or not _is_unicode_letter(token[0]) or not _is_unicode_letter(token[-1]):
        return False
    prev_was_punct = False
    for ch in token:
        if _is_unicode_letter(ch):
            prev_was_punct = False
        elif ch in _ALLOWED_INTERNAL_PUNCT and not prev_was_punct:
            prev_was_punct = True
        else:
            return False
    return True


def validate_student_name(raw_name: str) -> str:
    """Validate and normalize a student's full name for quiz submissions.

    Rules:
    - Reject control or format characters (Unicode category ``C*``).
    - Normalize NFC and collapse internal whitespace to single spaces.
    - Total length must be between 3 and 100 characters inclusive.
    - At least 2 whitespace-separated tokens.
    - Each token contains only Unicode letters with optional non-consecutive
      internal hyphens (``-``) or straight/curly apostrophes (``'``, ``’``).
    """
    if any(unicodedata.category(ch).startswith("C") for ch in raw_name):
        raise ValueError("Student name must not contain control characters.")

    normalized = " ".join(unicodedata.normalize("NFC", raw_name).split())
    if not (MIN_STUDENT_NAME_LENGTH <= len(normalized) <= MAX_STUDENT_NAME_LENGTH):
        raise ValueError(
            f"Student name must be between {MIN_STUDENT_NAME_LENGTH} and "
            f"{MAX_STUDENT_NAME_LENGTH} characters."
        )

    tokens = normalized.split(" ")
    if len(tokens) < 2:
        raise ValueError("Student name must include at least two words (first and last name).")

    if not all(_is_valid_name_token(token) for token in tokens):
        raise ValueError(
            "Student name may contain only letters, spaces, internal hyphens, and apostrophes."
        )

    return normalized


def _get_header_ci(headers: Mapping[str, str], name: str) -> str | None:
    target = name.lower()
    for key, value in headers.items():
        if key.lower() == target:
            return value
    return None


def extract_client_ip(
    headers: Mapping[str, str],
    direct_host: str | None = None,
) -> str:
    """Extract the client IP from proxy headers or the direct peer address.

    Precedence: leftmost non-empty entry in ``X-Forwarded-For`` ->
    ``X-Real-IP`` -> ``direct_host`` -> ``"unknown"``.
    """
    forwarded_for = _get_header_ci(headers, "X-Forwarded-For")
    if forwarded_for:
        for entry in forwarded_for.split(","):
            candidate = entry.strip()
            if candidate:
                return candidate

    real_ip = _get_header_ci(headers, "X-Real-IP")
    if real_ip and real_ip.strip():
        return real_ip.strip()

    if direct_host and direct_host.strip():
        return direct_host.strip()

    return "unknown"


def is_safe_redirect_url(target: str | None) -> bool:
    """Allow only relative internal paths starting with ``/`` (no ``//``, ``\\``, or control chars)."""
    if not target or not target.startswith("/"):
        return False
    if target.startswith("//") or "\\" in target:
        return False
    return not any(unicodedata.category(ch).startswith("C") for ch in target)
