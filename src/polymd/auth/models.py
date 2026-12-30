"""Domain models for authentication, session state, permissions, and rate limiting."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class Role(StrEnum):
    """Zero-registration session roles defined by ADR-0002."""

    SUPER_ADMIN = "super-admin"
    TEACHER = "teacher"
    DEMO = "demo"
    STUDENT = "student"


@dataclass(frozen=True)
class SessionPayload:
    """Decoded contents of a signed HMAC-SHA256 session cookie."""

    role: Role
    course_slug: str | None
    iat: int
    exp: int
    student_name: str | None = None


@dataclass(frozen=True)
class CookieAttributes:
    """HTTP cookie flags applied to platform and course session cookies."""

    httponly: bool
    samesite: Literal["lax"]
    secure: bool
    path: str


@dataclass(frozen=True)
class CoursePermissions:
    """Resolved capability flags for a caller accessing a specific Course."""

    role: Role | None
    can_view_course: bool
    can_bypass_drip: bool
    can_manage_course: bool
    can_manage_platform: bool


@dataclass(frozen=True)
class RateLimitResult:
    """Outcome of a lockout or sliding-window rate-limit check."""

    allowed: bool
    retry_after_seconds: int = 0
