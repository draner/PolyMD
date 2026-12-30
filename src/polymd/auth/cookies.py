"""HMAC-SHA256 signed session cookie codec and cookie attribute resolver."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
from collections.abc import Callable, Mapping
from typing import Any

from polymd.auth.models import CookieAttributes, Role, SessionPayload

ADMIN_COOKIE_NAME = "polymd_admin_session"
COURSE_COOKIE_PREFIX = "polymd_course_"
DEFAULT_SESSION_TTL_SECONDS = 86_400

_COURSE_SCOPED_ROLES = frozenset({Role.TEACHER, Role.DEMO, Role.STUDENT})


def course_cookie_name(slug: str) -> str:
    """Return the per-Course session cookie name for ``slug``."""
    return f"{COURSE_COOKIE_PREFIX}{slug}"


def _is_valid_role_scope(role: Role, course_slug: str | None) -> bool:
    if role is Role.SUPER_ADMIN:
        return course_slug is None
    if role in _COURSE_SCOPED_ROLES:
        return isinstance(course_slug, str) and bool(course_slug.strip())
    return False


def _sign(encoded_body: str, secret_key: str) -> str:
    return hmac.new(
        secret_key.encode("utf-8"),
        encoded_body.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()


def _is_strict_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def encode_session_cookie(payload: SessionPayload, secret_key: str) -> str:
    """Encode and HMAC-SHA256 sign a ``SessionPayload`` into ``<body>.<hex_sig>``."""
    if not secret_key or not secret_key.strip():
        raise ValueError("secret_key must not be empty or whitespace-only.")
    if not _is_valid_role_scope(payload.role, payload.course_slug):
        raise ValueError(
            f"Invalid role/course_slug combination: role={payload.role!r}, "
            f"course_slug={payload.course_slug!r}."
        )
    if not _is_strict_int(payload.iat) or not _is_strict_int(payload.exp):
        raise ValueError("Session timestamps iat and exp must be integers.")
    if payload.exp <= payload.iat:
        raise ValueError("Session exp timestamp must be strictly greater than iat.")

    data: dict[str, Any] = {
        "role": payload.role.value,
        "course_slug": payload.course_slug,
        "iat": payload.iat,
        "exp": payload.exp,
    }
    if payload.student_name is not None:
        data["student_name"] = payload.student_name

    raw_json = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8")
    encoded_body = base64.urlsafe_b64encode(raw_json).decode("ascii").rstrip("=")
    signature = _sign(encoded_body, secret_key)
    return f"{encoded_body}.{signature}"


def create_session_token(
    role: Role,
    secret_key: str,
    *,
    course_slug: str | None = None,
    student_name: str | None = None,
    ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
    now_fn: Callable[[], float] = time.time,
) -> str:
    """Create a freshly signed session token with ``ttl_seconds`` validity."""
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be a positive integer.")
    issued_at = int(now_fn())
    payload = SessionPayload(
        role=role,
        course_slug=course_slug,
        iat=issued_at,
        exp=issued_at + ttl_seconds,
        student_name=student_name,
    )
    return encode_session_cookie(payload, secret_key)


def decode_session_cookie(
    token: str | None,
    secret_key: str,
    *,
    now_fn: Callable[[], float] = time.time,
) -> SessionPayload | None:
    """Verify and decode a signed session cookie.

    Returns ``None`` on missing, malformed, wrong-signature, unknown-role,
    invalid ``role``/``course_slug`` combination, or expired tokens.
    """
    if not token or not secret_key or not secret_key.strip():
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None

    encoded_body, provided_sig = parts
    if not encoded_body or not provided_sig:
        return None

    expected_sig = _sign(encoded_body, secret_key)
    if not hmac.compare_digest(provided_sig.encode("utf-8"), expected_sig.encode("utf-8")):
        return None

    padding = "=" * (-len(encoded_body) % 4)
    try:
        raw_bytes = base64.urlsafe_b64decode((encoded_body + padding).encode("ascii"))
        data = json.loads(raw_bytes.decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None

    if not isinstance(data, dict):
        return None

    raw_role = data.get("role")
    if not isinstance(raw_role, str):
        return None
    try:
        role = Role(raw_role)
    except ValueError:
        return None

    course_slug = data.get("course_slug")
    if course_slug is not None and not isinstance(course_slug, str):
        return None
    if not _is_valid_role_scope(role, course_slug):
        return None

    iat = data.get("iat")
    exp = data.get("exp")
    if (
        not isinstance(iat, int)
        or isinstance(iat, bool)
        or not isinstance(exp, int)
        or isinstance(exp, bool)
    ):
        return None
    if exp <= iat or now_fn() >= exp:
        return None

    student_name = data.get("student_name")
    if student_name is not None and not isinstance(student_name, str):
        return None

    return SessionPayload(
        role=role,
        course_slug=course_slug,
        iat=iat,
        exp=exp,
        student_name=student_name,
    )


def _get_header_ci(headers: Mapping[str, str], name: str) -> str | None:
    target = name.lower()
    for key, value in headers.items():
        if key.lower() == target:
            return value
    return None


def resolve_cookie_attributes(
    *,
    cookie_secure: bool = False,
    env: str = "development",
    headers: Mapping[str, str] | None = None,
) -> CookieAttributes:
    """Resolve cookie security attributes for the current request environment.

    Always returns ``httponly=True``, ``samesite="lax"``, and ``path="/"`` so
    per-Course cookies are sent on both ``/c/{slug}/...`` HTML routes and
    ``/api/c/{slug}/...`` API routes.
    """
    is_https = False
    if headers:
        forwarded_proto = _get_header_ci(headers, "X-Forwarded-Proto")
        if forwarded_proto:
            first_proto = forwarded_proto.split(",")[0].strip().lower()
            is_https = first_proto == "https"

    secure = cookie_secure or env == "production" or is_https
    return CookieAttributes(
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )
