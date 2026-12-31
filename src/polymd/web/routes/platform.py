"""Platform-level routes: healthcheck and root course catalog."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import unquote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

from polymd.auth import (
    ADMIN_COOKIE_NAME,
    COURSE_COOKIE_PREFIX,
    Role,
    course_cookie_name,
    create_session_token,
    extract_client_ip,
    is_safe_redirect_url,
    resolve_cookie_attributes,
    verify_admin_key,
)
from polymd.i18n import t
from polymd.web.deps import (
    DEFAULT_ACCENT,
    get_state,
    load_cached_manifest,
    render_template,
    serve_confined_asset,
)

router = APIRouter()


@dataclass(frozen=True)
class CatalogCourseCard:
    """View model for a single listed course card on ``GET /``."""

    slug: str
    title: str
    code: str
    subtitle: str
    description: str
    organization: str
    duration: str
    language: str
    accent: str
    mode: str
    source_type: str
    session_count: int
    manifest_available: bool


@router.get("/healthz", response_class=JSONResponse)
async def healthz() -> dict[str, str]:
    """Lightweight unauthenticated container healthcheck endpoint."""
    return {"status": "ok"}


def _serve_platform_theme_asset(request: Request, attr: str) -> FileResponse:
    state = get_state(request)
    lang = state.config.platform.default_language
    config_dir = state.config.config_dir
    if config_dir is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.asset_not_found"))
    rel_path: str | None = getattr(state.config.platform.theme, attr)
    return serve_confined_asset(config_dir, rel_path, lang=lang)


PYODIDE_RUNTIME_CACHE_CONTROL = "public, max-age=86400"


@router.get("/runtime/pyodide/{asset_path:path}", response_class=FileResponse)
async def runtime_pyodide_asset(request: Request, asset_path: str) -> FileResponse:
    """Serve self-hosted Pyodide runtime assets strictly confined to ``local_dir``."""
    state = get_state(request)
    lang = state.config.platform.default_language
    runtime_cfg = state.config.platform.python_runtime
    if runtime_cfg.mode != "local" or runtime_cfg.resolved_local_dir is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.asset_not_found"))

    response = serve_confined_asset(
        runtime_cfg.resolved_local_dir,
        unquote(asset_path),
        lang=lang,
    )
    response.headers["Cache-Control"] = PYODIDE_RUNTIME_CACHE_CONTROL
    return response


@router.get("/platform/theme/logo", response_class=FileResponse)
async def platform_theme_logo(request: Request) -> FileResponse:
    """Serve the optional platform logo confined relative to ``polymd.yaml``."""
    return _serve_platform_theme_asset(request, "logo")


@router.get("/platform/theme/favicon", response_class=FileResponse)
async def platform_theme_favicon(request: Request) -> FileResponse:
    """Serve the optional platform favicon confined relative to ``polymd.yaml``."""
    return _serve_platform_theme_asset(request, "favicon")


@router.get("/", response_class=HTMLResponse)
async def catalog(request: Request) -> HTMLResponse:
    """Render the root catalog displaying only ``listed: true`` courses."""
    state = get_state(request)
    lang = state.config.platform.default_language
    cards: list[CatalogCourseCard] = []

    for course in state.config.listed_courses():
        manifest = load_cached_manifest(state, course)
        if manifest is not None:
            cards.append(
                CatalogCourseCard(
                    slug=course.slug,
                    title=manifest.title,
                    code=manifest.code,
                    subtitle=manifest.subtitle,
                    description=manifest.description,
                    organization=manifest.organization,
                    duration=manifest.duration,
                    language=manifest.language,
                    accent=manifest.theme.accent,
                    mode=course.access.mode,
                    source_type=course.source.type,
                    session_count=len(manifest.sessions),
                    manifest_available=True,
                )
            )
        else:
            cards.append(
                CatalogCourseCard(
                    slug=course.slug,
                    title=course.slug,
                    code="",
                    subtitle="",
                    description="",
                    organization="",
                    duration="",
                    language=lang,
                    accent=DEFAULT_ACCENT,
                    mode=course.access.mode,
                    source_type=course.source.type,
                    session_count=0,
                    manifest_available=False,
                )
            )

    return render_template(
        request,
        "catalog.html",
        {
            "lang": lang,
            "courses": cards,
            "course_count": len(cards),
        },
    )


def _render_platform_login(
    request: Request,
    *,
    next_url: str = "",
    error_message: str | None = None,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> HTMLResponse:
    state = get_state(request)
    lang = state.config.platform.default_language
    safe_next = next_url if is_safe_redirect_url(next_url) else ""
    response = render_template(
        request,
        "login.html",
        {
            "lang": lang,
            "login_target_title": state.config.platform.title,
            "login_heading": t(lang, "auth.platform_login_title"),
            "login_subtitle": t(lang, "auth.platform_login_subtitle"),
            "form_action": "/login",
            "next_url": safe_next,
            "error_message": error_message,
        },
        status_code=status_code,
    )
    if headers:
        for key, value in headers.items():
            response.headers[key] = value
    return response


@router.get("/login", response_class=HTMLResponse)
async def login_form(request: Request, next: str = "") -> HTMLResponse:
    """Render the platform ``super-admin`` sign-in form."""
    return _render_platform_login(request, next_url=next)


@router.post("/login", response_model=None)
async def login_submit(
    request: Request,
    password: str = Form(default=""),
    next: str = Form(default=""),
) -> Response:
    """Authenticate a platform ``super-admin`` with rate limiting and lockout."""
    state = get_state(request)
    lang = state.config.platform.default_language
    direct_host = request.client.host if request.client else None
    client_ip = extract_client_ip(request.headers, direct_host)
    rate_key = f"admin:{client_ip}"

    rate_result = state.login_limiter.check_and_record(rate_key)
    if not rate_result.allowed:
        return _render_platform_login(
            request,
            next_url=next,
            error_message=t(lang, "auth.rate_limited", seconds=rate_result.retry_after_seconds),
            status_code=429,
            headers={"Retry-After": str(rate_result.retry_after_seconds)},
        )

    lockout_result = state.login_lockout.check(rate_key)
    if not lockout_result.allowed:
        return _render_platform_login(
            request,
            next_url=next,
            error_message=t(lang, "auth.locked_out", seconds=lockout_result.retry_after_seconds),
            status_code=429,
            headers={"Retry-After": str(lockout_result.retry_after_seconds)},
        )

    if not verify_admin_key(password, state.settings):
        failure_result = state.login_lockout.record_failure(rate_key)
        if not failure_result.allowed:
            return _render_platform_login(
                request,
                next_url=next,
                error_message=t(
                    lang,
                    "auth.locked_out",
                    seconds=failure_result.retry_after_seconds,
                ),
                status_code=429,
                headers={"Retry-After": str(failure_result.retry_after_seconds)},
            )
        return _render_platform_login(
            request,
            next_url=next,
            error_message=t(lang, "auth.invalid_password"),
            status_code=401,
        )

    state.login_lockout.reset(rate_key)
    token = create_session_token(Role.SUPER_ADMIN, state.auth_secret_key)
    attrs = resolve_cookie_attributes(
        cookie_secure=state.settings.cookie_secure,
        env=state.settings.env,
        headers=request.headers,
    )
    target = next if is_safe_redirect_url(next) else "/admin"
    redirect = RedirectResponse(url=target, status_code=303)
    redirect.set_cookie(
        key=ADMIN_COOKIE_NAME,
        value=token,
        httponly=attrs.httponly,
        samesite=attrs.samesite,
        secure=attrs.secure,
        path=attrs.path,
    )
    return redirect


@router.get("/logout", response_class=RedirectResponse)
async def logout(
    request: Request,
    course: str | None = None,
    all: int = 0,
    next: str = "",
) -> RedirectResponse:
    """Clear platform and/or course session cookies and redirect safely."""
    state = get_state(request)
    if course is not None:
        course_entry = state.config.get_course(course)
        default_target = f"/c/{course_entry.slug}" if course_entry is not None else "/"
        target = next if is_safe_redirect_url(next) else default_target
        redirect = RedirectResponse(url=target, status_code=303)
        redirect.delete_cookie(key=course_cookie_name(course), path="/")
        return redirect

    target = next if is_safe_redirect_url(next) else "/"
    redirect = RedirectResponse(url=target, status_code=303)
    redirect.delete_cookie(key=ADMIN_COOKIE_NAME, path="/")
    if all:
        for cookie_key in list(request.cookies.keys()):
            if cookie_key.startswith(COURSE_COOKIE_PREFIX):
                redirect.delete_cookie(key=cookie_key, path="/")
    return redirect
