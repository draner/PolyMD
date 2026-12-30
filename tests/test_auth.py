"""Tests for the zero-registration PolyMD Auth & Security facade."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import threading

import pytest

from polymd.auth import (
    ADMIN_COOKIE_NAME,
    DEFAULT_LOCKOUT_COOLDOWN_SECONDS,
    DEFAULT_LOCKOUT_MAX_FAILURES,
    DEFAULT_LOGIN_RATE_LIMIT,
    DEFAULT_QUIZ_RATE_LIMIT,
    DEFAULT_SESSION_TTL_SECONDS,
    DEFAULT_WEBHOOK_RATE_LIMIT,
    MIN_AUTH_SECRET_LENGTH,
    CookieAttributes,
    CoursePermissions,
    LoginLockout,
    RateLimitResult,
    Role,
    SessionPayload,
    SlidingWindowRateLimiter,
    check_course_permissions,
    course_cookie_name,
    create_session_token,
    decode_session_cookie,
    encode_session_cookie,
    ensure_auth_config,
    extract_client_ip,
    is_safe_redirect_url,
    resolve_cookie_attributes,
    resolve_course_role,
    validate_student_name,
    verify_admin_key,
    verify_course_password,
)
from polymd.config import (
    ConfigValidationError,
    CourseAccessConfig,
    CourseEntry,
    LocalCourseSource,
    RuntimeSettings,
)

_SECRET = "s" * 40


class _FakeClock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSessionCookies:
    def test_cookie_names_and_default_ttl(self) -> None:
        assert ADMIN_COOKIE_NAME == "polymd_admin_session"
        assert course_cookie_name("intro-python") == "polymd_course_intro-python"
        assert DEFAULT_SESSION_TTL_SECONDS == 86_400

    def test_super_admin_cookie_round_trips_and_expires(self) -> None:
        clock = _FakeClock()
        token = create_session_token(Role.SUPER_ADMIN, _SECRET, now_fn=clock)

        payload = decode_session_cookie(token, _SECRET, now_fn=clock)
        assert payload is not None
        assert payload.role is Role.SUPER_ADMIN
        assert payload.course_slug is None
        assert payload.student_name is None
        assert payload.iat == 1_700_000_000
        assert payload.exp == 1_700_000_000 + 86_400

        clock.advance(86_399)
        assert decode_session_cookie(token, _SECRET, now_fn=clock) is not None

        clock.advance(1)
        assert decode_session_cookie(token, _SECRET, now_fn=clock) is None

    def test_course_scoped_cookie_round_trips_with_custom_ttl_and_student_name(self) -> None:
        clock = _FakeClock()
        token = create_session_token(
            Role.STUDENT,
            _SECRET,
            course_slug="agentic-ai",
            student_name="Élodie Martin",
            ttl_seconds=3600,
            now_fn=clock,
        )

        payload = decode_session_cookie(token, _SECRET, now_fn=clock)
        assert payload is not None
        assert payload.role is Role.STUDENT
        assert payload.course_slug == "agentic-ai"
        assert payload.student_name == "Élodie Martin"
        assert payload.exp - payload.iat == 3600

        clock.advance(3600)
        assert decode_session_cookie(token, _SECRET, now_fn=clock) is None

    def test_rejects_wrong_key_tampered_payload_tampered_signature_and_malformed(self) -> None:
        clock = _FakeClock()
        token = create_session_token(
            Role.TEACHER, _SECRET, course_slug="course-a", now_fn=clock
        )
        encoded_body, sig = token.split(".")

        # Wrong secret key
        assert decode_session_cookie(token, "other-secret-key", now_fn=clock) is None

        # Tampered payload (privilege escalation to super-admin without re-signing)
        forged_body = base64.urlsafe_b64encode(
            json.dumps(
                {
                    "role": "super-admin",
                    "course_slug": None,
                    "iat": int(clock.now),
                    "exp": int(clock.now) + 3600,
                }
            ).encode("utf-8")
        ).decode("ascii").rstrip("=")
        assert decode_session_cookie(f"{forged_body}.{sig}", _SECRET, now_fn=clock) is None

        # Tampered signature
        bad_sig = ("0" if sig[0] != "0" else "1") + sig[1:]
        assert decode_session_cookie(f"{encoded_body}.{bad_sig}", _SECRET, now_fn=clock) is None

        # Malformed tokens
        for bad in (None, "", "   ", "no-dot", "a.b.c", "!!!.deadbeef"):
            assert decode_session_cookie(bad, _SECRET, now_fn=clock) is None

        # Empty secret key
        assert decode_session_cookie(token, "", now_fn=clock) is None

    def test_rejects_signed_token_with_unknown_role_or_invalid_course_slug_combo(self) -> None:
        clock = _FakeClock()

        def _sign_raw(data: dict[str, object]) -> str:
            raw = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8")
            body = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
            digest = hmac.new(_SECRET.encode("utf-8"), body.encode("ascii"), hashlib.sha256).hexdigest()
            return f"{body}.{digest}"

        now_i = int(clock.now)
        # Unknown role
        assert decode_session_cookie(
            _sign_raw({"role": "root", "course_slug": None, "iat": now_i, "exp": now_i + 100}),
            _SECRET,
            now_fn=clock,
        ) is None
        # Super-admin with course_slug
        assert decode_session_cookie(
            _sign_raw(
                {"role": "super-admin", "course_slug": "c1", "iat": now_i, "exp": now_i + 100}
            ),
            _SECRET,
            now_fn=clock,
        ) is None
        # Course role missing course_slug
        assert decode_session_cookie(
            _sign_raw({"role": "teacher", "course_slug": None, "iat": now_i, "exp": now_i + 100}),
            _SECRET,
            now_fn=clock,
        ) is None
        # Bool disguised as int timestamp
        assert decode_session_cookie(
            _sign_raw({"role": "super-admin", "course_slug": None, "iat": False, "exp": True}),
            _SECRET,
            now_fn=clock,
        ) is None

    def test_encode_rejects_invalid_role_course_slug_combinations(self) -> None:
        with pytest.raises(ValueError):
            encode_session_cookie(
                SessionPayload(role=Role.SUPER_ADMIN, course_slug="oops", iat=1, exp=10),
                _SECRET,
            )
        with pytest.raises(ValueError):
            encode_session_cookie(
                SessionPayload(role=Role.TEACHER, course_slug=None, iat=1, exp=10),
                _SECRET,
            )
        with pytest.raises(ValueError):
            encode_session_cookie(
                SessionPayload(role=Role.SUPER_ADMIN, course_slug=None, iat=1, exp=10),
                "",
            )

    def test_cookie_attributes_always_httponly_lax_root_path_and_secure_when_needed(self) -> None:
        # Local HTTP development
        dev = resolve_cookie_attributes(cookie_secure=False, env="development", headers={})
        assert dev == CookieAttributes(httponly=True, samesite="lax", secure=False, path="/")

        # COOKIE_SECURE=true
        assert resolve_cookie_attributes(cookie_secure=True, env="development").secure is True

        # ENV=production
        assert resolve_cookie_attributes(cookie_secure=False, env="production").secure is True

        # Reverse proxy X-Forwarded-Proto: https (case-insensitive header and value)
        proxied = resolve_cookie_attributes(
            cookie_secure=False,
            env="development",
            headers={"x-forwarded-proto": "HTTPS"},
        )
        assert proxied.secure is True
        assert proxied.path == "/"
        assert proxied.httponly is True
        assert proxied.samesite == "lax"

        # Comma-separated X-Forwarded-Proto chain (leftmost wins)
        proxied_chain = resolve_cookie_attributes(
            headers={"X-Forwarded-Proto": "https, http"}
        )
        assert proxied_chain.secure is True

        # HTTP proxy header leaves Secure False in dev
        assert (
            resolve_cookie_attributes(headers={"X-Forwarded-Proto": "http"}).secure is False
        )


def _make_course(
    slug: str,
    *,
    mode: str = "password",
    listed: bool = True,
    student_env: str | None = "STUDENT_PW",
    demo_env: str | None = "DEMO_PW",
    teacher_env: str | None = "TEACHER_PW",
) -> CourseEntry:
    access_mode = "password" if mode == "password" else "public"
    return CourseEntry(
        slug=slug,
        source=LocalCourseSource(path="./course"),
        listed=listed,
        access=CourseAccessConfig(
            mode=access_mode,
            student_password_env=student_env if mode == "password" else None,
            demo_password_env=demo_env,
            teacher_password_env=teacher_env,
        ),
    )


class TestCredentialsAndStartupGuard:
    def test_production_requires_admin_key_and_strong_auth_secret(self) -> None:
        assert MIN_AUTH_SECRET_LENGTH == 32

        missing_admin = RuntimeSettings(env="production", auth_secret_key="x" * 32)
        with pytest.raises((ConfigValidationError, ValueError)):
            ensure_auth_config(missing_admin)

        blank_admin = RuntimeSettings(
            env="production", polymd_admin_key="   ", auth_secret_key="x" * 32
        )
        with pytest.raises((ConfigValidationError, ValueError)):
            ensure_auth_config(blank_admin)

        missing_secret = RuntimeSettings(env="production", polymd_admin_key="admin-pass")
        with pytest.raises((ConfigValidationError, ValueError)):
            ensure_auth_config(missing_secret)

        weak_secret = RuntimeSettings(
            env="production", polymd_admin_key="admin-pass", auth_secret_key="x" * 31
        )
        with pytest.raises((ConfigValidationError, ValueError)):
            ensure_auth_config(weak_secret)

        blank_secret = RuntimeSettings(
            env="production", polymd_admin_key="admin-pass", auth_secret_key=" " * 40
        )
        with pytest.raises((ConfigValidationError, ValueError)):
            ensure_auth_config(blank_secret)

        valid = RuntimeSettings(
            env="production", polymd_admin_key="admin-pass", auth_secret_key="k" * 32
        )
        assert ensure_auth_config(valid) == "k" * 32

    def test_development_generates_ephemeral_key_with_warning_when_missing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        settings = RuntimeSettings(env="development")
        with caplog.at_level(logging.WARNING):
            key_a = ensure_auth_config(settings)
            key_b = ensure_auth_config(settings)

        assert len(key_a) >= 32
        assert key_a != key_b
        assert any(rec.levelno == logging.WARNING for rec in caplog.records)

        configured = RuntimeSettings(env="development", auth_secret_key="dev-secret-key")
        assert ensure_auth_config(configured) == "dev-secret-key"

    def test_verify_admin_key_uses_constant_time_and_rejects_unset_or_empty(self) -> None:
        settings = RuntimeSettings(polymd_admin_key="clé-admin-2026")
        assert verify_admin_key("clé-admin-2026", settings) is True
        assert verify_admin_key("wrong", settings) is False
        assert verify_admin_key("", settings) is False

        assert verify_admin_key("", RuntimeSettings(polymd_admin_key=None)) is False
        assert verify_admin_key("anything", RuntimeSettings(polymd_admin_key="   ")) is False

    def test_verify_course_password_precedence_and_mode_rules(self) -> None:
        course_pw = _make_course("pw-course", mode="password")
        env = {
            "TEACHER_PW": "t-secret",
            "DEMO_PW": "d-secret",
            "STUDENT_PW": "s-secret",
        }
        assert verify_course_password("t-secret", course_pw, environ=env) is Role.TEACHER
        assert verify_course_password("d-secret", course_pw, environ=env) is Role.DEMO
        assert verify_course_password("s-secret", course_pw, environ=env) is Role.STUDENT
        assert verify_course_password("nope", course_pw, environ=env) is None
        assert verify_course_password("", course_pw, environ=env) is None

        # Precedence when passwords match across roles: teacher > demo > student
        shared_env = {"TEACHER_PW": "same", "DEMO_PW": "same", "STUDENT_PW": "same"}
        assert verify_course_password("same", course_pw, environ=shared_env) is Role.TEACHER
        demo_student_env = {"DEMO_PW": "same", "STUDENT_PW": "same"}
        assert verify_course_password("same", course_pw, environ=demo_student_env) is Role.DEMO

        # Public mode still allows teacher/demo, never student
        course_pub = _make_course("pub-course", mode="public")
        assert verify_course_password("t-secret", course_pub, environ=env) is Role.TEACHER
        assert verify_course_password("d-secret", course_pub, environ=env) is Role.DEMO
        assert verify_course_password("s-secret", course_pub, environ=env) is None

        # Unset or empty env vars never match
        empty_env = {"TEACHER_PW": "", "DEMO_PW": "   ", "STUDENT_PW": ""}
        assert verify_course_password("", course_pw, environ=empty_env) is None
        assert verify_course_password("   ", course_pw, environ=empty_env) is None


class TestAccessAndRoleResolver:
    def test_cross_course_isolation_gives_zero_privilege_on_other_courses(self) -> None:
        course_a = _make_course("course-a", mode="password")
        course_b = _make_course("course-b", mode="password")

        for role in (Role.TEACHER, Role.DEMO, Role.STUDENT):
            session_a = SessionPayload(role=role, course_slug="course-a", iat=1, exp=9999)
            assert resolve_course_role(course_a, course_session=session_a) is role
            assert resolve_course_role(course_b, course_session=session_a) is None

            perms_b = check_course_permissions(course_b, course_session=session_a)
            assert perms_b == CoursePermissions(
                role=None,
                can_view_course=False,
                can_bypass_drip=False,
                can_manage_course=False,
                can_manage_platform=False,
            )

    def test_super_admin_has_full_access_to_listed_and_unlisted_courses(self) -> None:
        listed_pub = _make_course("open-course", mode="public", listed=True)
        unlisted_pw = _make_course("secret-course", mode="password", listed=False)
        admin_session = SessionPayload(role=Role.SUPER_ADMIN, course_slug=None, iat=1, exp=9999)
        student_session = SessionPayload(
            role=Role.STUDENT, course_slug="secret-course", iat=1, exp=9999
        )

        for course in (listed_pub, unlisted_pw):
            assert (
                resolve_course_role(
                    course, admin_session=admin_session, course_session=student_session
                )
                is Role.SUPER_ADMIN
            )
            assert check_course_permissions(
                course, admin_session=admin_session, course_session=student_session
            ) == CoursePermissions(
                role=Role.SUPER_ADMIN,
                can_view_course=True,
                can_bypass_drip=True,
                can_manage_course=True,
                can_manage_platform=True,
            )

    def test_capability_matrix_for_public_and_password_modes(self) -> None:
        pub = _make_course("pub", mode="public")
        pw = _make_course("pw", mode="password")

        # Unauthenticated
        assert check_course_permissions(pub) == CoursePermissions(
            role=None,
            can_view_course=True,
            can_bypass_drip=False,
            can_manage_course=False,
            can_manage_platform=False,
        )
        assert check_course_permissions(pw) == CoursePermissions(
            role=None,
            can_view_course=False,
            can_bypass_drip=False,
            can_manage_course=False,
            can_manage_platform=False,
        )

        # Student (subject to drip)
        student_pw = SessionPayload(role=Role.STUDENT, course_slug="pw", iat=1, exp=9999)
        assert check_course_permissions(pw, course_session=student_pw) == CoursePermissions(
            role=Role.STUDENT,
            can_view_course=True,
            can_bypass_drip=False,
            can_manage_course=False,
            can_manage_platform=False,
        )

        # Demo (read-only drip bypass on both public and password)
        demo_pub = SessionPayload(role=Role.DEMO, course_slug="pub", iat=1, exp=9999)
        assert check_course_permissions(pub, course_session=demo_pub) == CoursePermissions(
            role=Role.DEMO,
            can_view_course=True,
            can_bypass_drip=True,
            can_manage_course=False,
            can_manage_platform=False,
        )

        # Teacher (course-scoped manage + drip bypass)
        teacher_pub = SessionPayload(role=Role.TEACHER, course_slug="pub", iat=1, exp=9999)
        assert check_course_permissions(pub, course_session=teacher_pub) == CoursePermissions(
            role=Role.TEACHER,
            can_view_course=True,
            can_bypass_drip=True,
            can_manage_course=True,
            can_manage_platform=False,
        )

        # Malformed admin_session with course_slug is ignored
        bad_admin = SessionPayload(role=Role.SUPER_ADMIN, course_slug="pub", iat=1, exp=9999)
        assert resolve_course_role(pub, admin_session=bad_admin) is None


class TestValidatorsAndClientIp:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Alice Martin", "Alice Martin"),
            ("  Élodie   Saint-Clair  ", "Élodie Saint-Clair"),
            ("Jean-Luc O'Connor", "Jean-Luc O'Connor"),
            ("Claire D’Arcy", "Claire D’Arcy"),
            ("E\u0301lodie Martin", "Élodie Martin"),
            ("A B", "A B"),
            ("François Müller-Vidal de la Tour", "François Müller-Vidal de la Tour"),
            ("X" + " " + ("y" * 98), "X " + ("y" * 98)),  # exactly 100 chars
        ],
    )
    def test_validate_student_name_accepts_valid_names(self, raw: str, expected: str) -> None:
        assert validate_student_name(raw) == expected

    @pytest.mark.parametrize(
        "bad",
        [
            "",
            "   ",
            "Alice",  # single word
            "A ",  # too short & single word
            "Alice 2",  # digit
            "Alice1 Martin",  # digit
            "Alice <script>",  # symbols
            "Alice! Martin",  # punctuation
            "Alice_Martin Bob",  # underscore
            "Alice\x00 Martin",  # null control char
            "Alice\nMartin",  # newline control char
            "Alice\tMartin",  # tab control char
            "Alice\u200b Martin",  # zero-width format char
            "-Alice Martin",  # leading hyphen
            "Alice- Martin",  # trailing hyphen
            "O''Connor Alice",  # consecutive apostrophes
            "Jean--Luc Martin",  # consecutive hyphens
            "'Alice Martin",  # leading apostrophe
            "Alice - Martin",  # standalone hyphen token
            "X " + ("y" * 99),  # 101 chars
        ],
    )
    def test_validate_student_name_rejects_invalid_names(self, bad: str) -> None:
        with pytest.raises(ValueError):
            validate_student_name(bad)

    def test_extract_client_ip_precedence_and_fallback(self) -> None:
        assert (
            extract_client_ip(
                {"X-Forwarded-For": "203.0.113.10, 10.0.0.1", "X-Real-IP": "198.51.100.2"},
                direct_host="127.0.0.1",
            )
            == "203.0.113.10"
        )
        # Case-insensitive + skips empty leading entries
        assert (
            extract_client_ip({"x-forwarded-for": " , 203.0.113.7, 10.0.0.2"})
            == "203.0.113.7"
        )
        # Fallback to X-Real-IP
        assert (
            extract_client_ip({"x-real-ip": " 198.51.100.9 "}, direct_host="127.0.0.1")
            == "198.51.100.9"
        )
        # Fallback to direct peer host
        assert extract_client_ip({}, direct_host="192.0.2.5") == "192.0.2.5"
        # Fallback to "unknown"
        assert extract_client_ip({}, direct_host=None) == "unknown"
        assert extract_client_ip({"X-Forwarded-For": "   "}, direct_host="  ") == "unknown"

    def test_is_safe_redirect_url_blocks_open_redirects(self) -> None:
        assert is_safe_redirect_url("/") is True
        assert is_safe_redirect_url("/admin") is True
        assert is_safe_redirect_url("/c/intro-python/session/s1?tab=lab") is True

        for bad in (
            None,
            "",
            "admin",
            "//evil.example.com",
            "/\\evil.example.com",
            "https://evil.example.com/phish",
            "javascript:alert(1)",
            "/ok\r\nSet-Cookie: evil=1",
            "/ok\x00",
        ):
            assert is_safe_redirect_url(bad) is False


class TestLockoutAndRateLimiter:
    def test_default_thresholds_match_contract(self) -> None:
        assert DEFAULT_LOCKOUT_MAX_FAILURES == 5
        assert DEFAULT_LOCKOUT_COOLDOWN_SECONDS == 900.0
        assert DEFAULT_LOGIN_RATE_LIMIT == (10, 60.0)
        assert DEFAULT_QUIZ_RATE_LIMIT == (20, 60.0)
        assert DEFAULT_WEBHOOK_RATE_LIMIT == (30, 60.0)

    def test_login_lockout_blocks_after_threshold_and_recovers_after_cooldown(self) -> None:
        clock = _FakeClock(start=100.0)
        lockout = LoginLockout(now_fn=clock)

        assert lockout.check("203.0.113.1:course-a") == RateLimitResult(
            allowed=True, retry_after_seconds=0
        )

        # Failures 1..4 stay allowed
        for _ in range(4):
            assert lockout.record_failure("203.0.113.1:course-a").allowed is True

        # 5th failure triggers 15-minute cooldown
        fifth = lockout.record_failure("203.0.113.1:course-a")
        assert fifth == RateLimitResult(allowed=False, retry_after_seconds=900)

        # Distinct key remains unaffected
        assert lockout.check("203.0.113.2:course-a").allowed is True

        # Advances partway through cooldown
        clock.advance(299.5)
        blocked = lockout.check("203.0.113.1:course-a")
        assert blocked == RateLimitResult(allowed=False, retry_after_seconds=601)

        # Cooldown expiry resets state
        clock.advance(600.5)
        assert lockout.check("203.0.113.1:course-a") == RateLimitResult(
            allowed=True, retry_after_seconds=0
        )
        # Fresh counter after expiry requires full 5 failures again
        for _ in range(4):
            assert lockout.record_failure("203.0.113.1:course-a").allowed is True
        assert lockout.record_failure("203.0.113.1:course-a").allowed is False

    def test_login_lockout_reset_clears_failures_and_cooldown(self) -> None:
        clock = _FakeClock(start=50.0)
        lockout = LoginLockout(max_failures=2, cooldown_seconds=60.0, now_fn=clock)

        lockout.record_failure("client")
        assert lockout.record_failure("client").allowed is False

        lockout.reset("client")
        assert lockout.check("client") == RateLimitResult(allowed=True, retry_after_seconds=0)
        assert lockout.record_failure("client").allowed is True

    def test_sliding_window_rate_limiter_throttles_and_recovers(self) -> None:
        clock = _FakeClock(start=0.0)
        limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=60.0, now_fn=clock)

        assert limiter.check_and_record("ip1") == RateLimitResult(
            allowed=True, retry_after_seconds=0
        )
        clock.advance(10.0)
        assert limiter.check_and_record("ip1").allowed is True
        clock.advance(10.0)
        assert limiter.check_and_record("ip1").allowed is True

        # 4th request at t=20 is rejected; oldest request at t=0 expires at t=60 -> retry_after=40
        denied = limiter.check_and_record("ip1")
        assert denied == RateLimitResult(allowed=False, retry_after_seconds=40)

        # Other key is independent
        assert limiter.check_and_record("ip2").allowed is True

        # Advance to t=59.9: still blocked (1s left)
        clock.advance(39.9)
        assert limiter.check_and_record("ip1") == RateLimitResult(
            allowed=False, retry_after_seconds=1
        )

        # Advance to t=60.0: oldest slot expires, one request allowed again
        clock.advance(0.1)
        assert limiter.check_and_record("ip1").allowed is True
        # Next request is blocked until t=70 (10s)
        assert limiter.check_and_record("ip1") == RateLimitResult(
            allowed=False, retry_after_seconds=10
        )

    def test_rate_limiter_and_lockout_are_thread_safe(self) -> None:
        clock = _FakeClock(start=0.0)
        limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60.0, now_fn=clock)
        results: list[bool] = []
        results_lock = threading.Lock()

        def _hit() -> None:
            res = limiter.check_and_record("shared")
            with results_lock:
                results.append(res.allowed)

        threads = [threading.Thread(target=_hit) for _ in range(30)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert results.count(True) == 10
        assert results.count(False) == 20




