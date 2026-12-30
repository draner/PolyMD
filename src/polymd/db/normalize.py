"""Deterministic Normalized Student Key helper."""

from __future__ import annotations

import unicodedata


def normalize_student_key(full_name: str) -> str:
    """Return a canonical, accent-stripped, lowercased, token-sorted student key.

    Steps:
    1. Unicode NFKD decomposition.
    2. Strip combining diacritical marks.
    3. Lowercase.
    4. Replace non-alphanumeric characters (hyphens, apostrophes, punctuation) with spaces.
    5. Split on whitespace, sort tokens lexicographically, and join with a single space.
    """
    decomposed = unicodedata.normalize("NFKD", full_name)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = stripped.lower()
    cleaned = "".join(ch if ch.isalnum() else " " for ch in lowered)
    tokens = sorted(cleaned.split())
    return " ".join(tokens)
