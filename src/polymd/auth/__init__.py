"""Zero-registration authentication, Role resolution, and security controls."""

from polymd.auth.access import check_course_permissions, resolve_course_role
from polymd.auth.cookies import (
    ADMIN_COOKIE_NAME,
    COURSE_COOKIE_PREFIX,
    DEFAULT_SESSION_TTL_SECONDS,
    course_cookie_name,
    create_session_token,
    decode_session_cookie,
    encode_session_cookie,
    resolve_cookie_attributes,
)
from polymd.auth.credentials import (
    MIN_AUTH_SECRET_LENGTH,
    ensure_auth_config,
    verify_admin_key,
    verify_course_password,
)
from polymd.auth.limiter import (
    DEFAULT_LOCKOUT_COOLDOWN_SECONDS,
    DEFAULT_LOCKOUT_MAX_FAILURES,
    DEFAULT_LOGIN_RATE_LIMIT,
    DEFAULT_QUIZ_RATE_LIMIT,
    DEFAULT_WEBHOOK_RATE_LIMIT,
    LoginLockout,
    SlidingWindowRateLimiter,
)
from polymd.auth.models import (
    CookieAttributes,
    CoursePermissions,
    RateLimitResult,
    Role,
    SessionPayload,
)
from polymd.auth.validators import (
    extract_client_ip,
    is_safe_redirect_url,
    validate_student_name,
)

__all__ = [
    "ADMIN_COOKIE_NAME",
    "COURSE_COOKIE_PREFIX",
    "DEFAULT_LOCKOUT_COOLDOWN_SECONDS",
    "DEFAULT_LOCKOUT_MAX_FAILURES",
    "DEFAULT_LOGIN_RATE_LIMIT",
    "DEFAULT_QUIZ_RATE_LIMIT",
    "DEFAULT_SESSION_TTL_SECONDS",
    "DEFAULT_WEBHOOK_RATE_LIMIT",
    "MIN_AUTH_SECRET_LENGTH",
    "CookieAttributes",
    "CoursePermissions",
    "LoginLockout",
    "RateLimitResult",
    "Role",
    "SessionPayload",
    "SlidingWindowRateLimiter",
    "check_course_permissions",
    "course_cookie_name",
    "create_session_token",
    "decode_session_cookie",
    "encode_session_cookie",
    "ensure_auth_config",
    "extract_client_ip",
    "is_safe_redirect_url",
    "resolve_cookie_attributes",
    "resolve_course_role",
    "validate_student_name",
    "verify_admin_key",
    "verify_course_password",
]
