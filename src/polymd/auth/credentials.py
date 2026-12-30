"""Startup secret guard and constant-time credential verification."""

from __future__ import annotations

import hmac
import logging
import secrets
from collections.abc import Mapping

from polymd.auth.models import Role
from polymd.config import (
    ConfigValidationError,
    CourseEntry,
    RuntimeSettings,
    resolve_env_secret,
)

logger = logging.getLogger(__name__)

MIN_AUTH_SECRET_LENGTH = 32


def _constant_time_equals(submitted: str, expected: str | None) -> bool:
    if not submitted or expected is None or not expected.strip():
        return False
    return hmac.compare_digest(submitted.encode("utf-8"), expected.encode("utf-8"))


def ensure_auth_config(settings: RuntimeSettings) -> str:
    """Validate startup authentication secrets and return the effective signing key.

    In ``production``, raises ``ConfigValidationError`` if ``POLYMD_ADMIN_KEY`` is
    missing/blank or ``AUTH_SECRET_KEY`` is missing or shorter than 32 characters.
    In ``development``, generates an ephemeral random key with a warning log when
    ``AUTH_SECRET_KEY`` is unset or blank.
    """
    if settings.env == "production":
        if settings.polymd_admin_key is None or not settings.polymd_admin_key.strip():
            raise ConfigValidationError(
                "POLYMD_ADMIN_KEY must be set to a non-empty value when ENV=production."
            )
        secret_key = settings.auth_secret_key
        if secret_key is None or len(secret_key.strip()) < MIN_AUTH_SECRET_LENGTH:
            raise ConfigValidationError(
                f"AUTH_SECRET_KEY must be at least {MIN_AUTH_SECRET_LENGTH} characters "
                "when ENV=production."
            )
        return secret_key

    if settings.auth_secret_key is None or not settings.auth_secret_key.strip():
        logger.warning(
            "AUTH_SECRET_KEY is not set in development mode; generating an ephemeral "
            "signing key (existing sessions will be invalidated on restart)."
        )
        return secrets.token_hex(32)

    return settings.auth_secret_key


def verify_admin_key(submitted_password: str, settings: RuntimeSettings) -> bool:
    """Verify the platform ``super-admin`` password in constant time."""
    return _constant_time_equals(submitted_password, settings.polymd_admin_key)


def verify_course_password(
    submitted_password: str,
    course: CourseEntry,
    *,
    environ: Mapping[str, str] | None = None,
) -> Role | None:
    """Verify a course password in strict precedence: ``TEACHER`` -> ``DEMO`` -> ``STUDENT``.

    ``TEACHER`` and ``DEMO`` credentials are accepted in both ``"public"`` and
    ``"password"`` Access Modes; ``STUDENT`` is only checked when ``mode == "password"``.
    Unset or empty environment variables never match.
    """
    if not submitted_password:
        return None

    checks: list[tuple[Role, str | None]] = [
        (Role.TEACHER, course.access.teacher_password_env),
        (Role.DEMO, course.access.demo_password_env),
    ]
    if course.access.mode == "password":
        checks.append((Role.STUDENT, course.access.student_password_env))

    for role, env_var in checks:
        expected = resolve_env_secret(env_var, environ=environ)
        if _constant_time_equals(submitted_password, expected):
            return role

    return None
