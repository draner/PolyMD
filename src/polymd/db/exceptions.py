"""Domain exceptions for the PolyMD persistence layer."""

from __future__ import annotations


class DatabaseError(Exception):
    """Base error for persistence layer failures."""


class DuplicateSubmissionError(DatabaseError):
    """Raised when a single-attempt quiz submission violates uniqueness."""
