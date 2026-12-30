"""Shared FastAPI request helpers, manifest cache, and template rendering utilities."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from polymd import __version__
from polymd.auth import (
    ADMIN_COOKIE_NAME,
    CoursePermissions,
    SessionPayload,
    check_course_permissions,
    course_cookie_name,
    decode_session_cookie,
    extract_client_ip,
)
from polymd.config import (
    ConfigError,
    CourseEntry,
    CourseManifest,
    load_course_manifest,
)
from polymd.db import SessionDripSpec
from polymd.i18n import t

if TYPE_CHECKING:
    from polymd.web.app import AppState

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
DEFAULT_ACCENT = "#1e3a8a"


def create_templates() -> Jinja2Templates:
    """Create the configured Jinja2Templates instance with i18n and PolyMD globals."""
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    templates.env.globals["t"] = t
    templates.env.globals["polymd_version"] = __version__
    templates.env.globals["default_accent"] = DEFAULT_ACCENT
    return templates


def get_state(request: Request) -> AppState:
    """Return the typed ``AppState`` attached to ``app.state.polymd``."""
    state: AppState = request.app.state.polymd
    return state


def get_templates(request: Request) -> Jinja2Templates:
    """Return the shared ``Jinja2Templates`` instance from ``app.state``."""
    templates: Jinja2Templates = request.app.state.templates
    return templates


def get_admin_session(request: Request) -> SessionPayload | None:
    """Decode the platform ``super-admin`` cookie, if present and valid."""
    state = get_state(request)
    token = request.cookies.get(ADMIN_COOKIE_NAME)
    return decode_session_cookie(token, state.auth_secret_key)


def get_course_session(request: Request, slug: str) -> SessionPayload | None:
    """Decode the per-course session cookie for ``slug``, if present and valid."""
    state = get_state(request)
    token = request.cookies.get(course_cookie_name(slug))
    return decode_session_cookie(token, state.auth_secret_key)


def get_course_permissions(request: Request, course: CourseEntry) -> CoursePermissions:
    """Resolve effective role and capability flags for the current request on ``course``."""
    return check_course_permissions(
        course,
        admin_session=get_admin_session(request),
        course_session=get_course_session(request, course.slug),
    )


def load_cached_manifest(state: AppState, course: CourseEntry) -> CourseManifest | None:
    """Load and cache a course's ``CourseManifest``, returning ``None`` if unavailable."""
    with state.manifest_lock:
        cached = state.manifest_cache.get(course.slug)
    if cached is not None:
        return cached

    try:
        course_root = state.sync_service.resolve_course_root(course)
        manifest = load_course_manifest(course_root)
    except (ConfigError, FileNotFoundError, OSError):
        return None

    with state.manifest_lock:
        state.manifest_cache[course.slug] = manifest
    return manifest


def invalidate_manifest(state: AppState, slug: str) -> None:
    """Evict a course's cached ``CourseManifest`` after a sync operation."""
    with state.manifest_lock:
        state.manifest_cache.pop(slug, None)


def build_session_drip_specs(manifest: CourseManifest) -> list[SessionDripSpec]:
    """Convert ``CourseManifest.sessions`` into lightweight ``SessionDripSpec`` entries."""
    return [
        SessionDripSpec(
            session_id=session.id,
            content_types=session.configured_content_types(),
        )
        for session in manifest.sessions
    ]


def ensure_course_drip_defaults(
    state: AppState,
    course_slug: str,
    manifest: CourseManifest,
) -> dict[str, dict[str, bool]]:
    """Idempotently initialize Drip Content defaults for ``course_slug``."""
    specs = build_session_drip_specs(manifest)
    return state.drip_repo.initialize_defaults(
        course_slug,
        specs,
        first_session_open=manifest.defaults.first_session_open,
        unlock_all=manifest.defaults.unlock_all,
    )


def get_client_ip(request: Request) -> str:
    """Return the proxy-aware client IP for ``request``."""
    direct_host = request.client.host if request.client else None
    return extract_client_ip(request.headers, direct_host)


def build_course_login_redirect(request: Request, slug: str) -> RedirectResponse:
    """Redirect unauthenticated visitors to ``/c/{slug}/login`` preserving ``next``."""
    target = request.url.path
    if request.url.query:
        target = f"{target}?{request.url.query}"
    return RedirectResponse(
        url=f"/c/{slug}/login?next={quote(target, safe='/')}",
        status_code=303,
    )


def require_course_and_manifest(
    state: AppState,
    slug: str,
) -> tuple[CourseEntry, CourseManifest]:
    """Return ``(course, manifest)`` or raise ``404`` / ``503``."""
    course = state.config.get_course(slug)
    if course is None:
        raise HTTPException(status_code=404, detail="Course not found")
    manifest = load_cached_manifest(state, course)
    if manifest is None:
        lang = state.config.platform.default_language
        raise HTTPException(status_code=503, detail=t(lang, "catalog.manifest_error"))
    return course, manifest


def build_course_context(
    request: Request,
    course: CourseEntry,
    manifest: CourseManifest,
    perms: CoursePermissions,
) -> dict[str, Any]:
    """Return standard base-layout context values for course-scoped HTML pages."""
    return {
        "lang": manifest.language,
        "course": course,
        "manifest": manifest,
        "course_slug": course.slug,
        "course_title": manifest.title,
        "course_accent": manifest.theme.accent,
        "course_perms": perms,
        "course_session": get_course_session(request, course.slug),
        "has_resources": manifest.has_resources(),
        "has_assessments": manifest.has_assessments(),
    }


def render_template(
    request: Request,
    template_name: str,
    context: dict[str, Any],
    *,
    status_code: int = 200,
) -> HTMLResponse:
    """Render a Jinja2 template with consistent PolyMD base layout context."""
    state = get_state(request)
    templates = get_templates(request)
    lang = context.get("lang") or state.config.platform.default_language
    merged: dict[str, Any] = {
        "lang": lang,
        "platform": state.config.platform,
        "course_accent": DEFAULT_ACCENT,
        "admin_session": get_admin_session(request),
        "course_slug": None,
        "course_title": None,
        "current_path": request.url.path,
        **context,
    }
    return templates.TemplateResponse(request, template_name, merged, status_code=status_code)
