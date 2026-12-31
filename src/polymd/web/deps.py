"""Shared FastAPI request helpers, manifest cache, and template rendering utilities."""

from __future__ import annotations

import html as html_lib
import json
import mimetypes
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, unquote

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from polymd import __version__
from polymd.auth import (
    ADMIN_COOKIE_NAME,
    CoursePermissions,
    Role,
    SessionPayload,
    check_course_permissions,
    course_cookie_name,
    decode_session_cookie,
    extract_client_ip,
)
from polymd.config import (
    DEFAULT_PYODIDE_CDN_URL,
    ConfigError,
    CourseEntry,
    CourseManifest,
    PathTraversalError,
    PlatformThemeConfig,
    PythonRuntimeConfig,
    ThemeConfig,
    accessible_ink,
    compute_accessible_dark_accent,
    load_course_manifest,
    resolve_safe_path,
    validate_relative_path,
)
from polymd.db import SessionDripSpec
from polymd.i18n import t
from polymd.markdown import NotebookDocument, RenderLabels

if TYPE_CHECKING:
    from polymd.web.app import AppState

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
DEFAULT_ACCENT = "#1e3a8a"


@dataclass(frozen=True)
class ResolvedTheme:
    """Normalized light/dark visual tokens and branding URLs for template rendering."""

    accent: str
    accent_dark: str
    accent_ink: str
    accent_dark_ink: str
    mode: str
    font: str
    logo_url: str | None
    favicon_url: str | None
    scope: str


@dataclass(frozen=True)
class CourseSwitcherItem:
    """Compact course pill rendered in the top command bar."""

    slug: str
    label: str
    title: str
    is_active: bool


@dataclass(frozen=True)
class SidebarSessionItem:
    """Drip-aware Session navigation item for the collapsible Course sidebar."""

    id: str
    badge: str
    title: str
    is_open: bool
    unlocked_count: int
    total_count: int
    has_slides: bool


def resolve_theme(
    platform_theme: PlatformThemeConfig,
    course_theme: ThemeConfig | None = None,
    *,
    course_slug: str | None = None,
    can_view_course_branding: bool = True,
) -> ResolvedTheme:
    """Resolve effective CSS tokens, mode, font, and safe branding URLs."""
    if course_theme is not None and course_slug is not None:
        accent = course_theme.accent
        accent_dark = course_theme.accent_dark or compute_accessible_dark_accent(accent)
        quoted_slug = quote(course_slug, safe="")
        logo_url = (
            f"/c/{quoted_slug}/theme/logo"
            if can_view_course_branding and course_theme.logo
            else None
        )
        favicon_url = (
            f"/c/{quoted_slug}/theme/favicon"
            if can_view_course_branding and course_theme.favicon
            else None
        )
        return ResolvedTheme(
            accent=accent,
            accent_dark=accent_dark,
            accent_ink=accessible_ink(accent),
            accent_dark_ink=accessible_ink(accent_dark),
            mode=course_theme.mode,
            font=course_theme.font,
            logo_url=logo_url,
            favicon_url=favicon_url,
            scope=f"course:{course_slug}",
        )

    accent = platform_theme.accent
    accent_dark = platform_theme.accent_dark or compute_accessible_dark_accent(accent)
    return ResolvedTheme(
        accent=accent,
        accent_dark=accent_dark,
        accent_ink=accessible_ink(accent),
        accent_dark_ink=accessible_ink(accent_dark),
        mode=platform_theme.mode,
        font="editorial",
        logo_url="/platform/theme/logo" if platform_theme.logo else None,
        favicon_url="/platform/theme/favicon" if platform_theme.favicon else None,
        scope="platform",
    )


def build_course_switcher(
    state: AppState,
    *,
    active_slug: str | None = None,
) -> list[CourseSwitcherItem]:
    """Return course switcher pills for listed courses plus the active unlisted course."""
    items: list[CourseSwitcherItem] = []
    for entry in state.config.courses:
        if not entry.listed and entry.slug != active_slug:
            continue
        manifest = load_cached_manifest(state, entry)
        label = manifest.code if manifest and manifest.code else entry.slug
        title = manifest.title if manifest else entry.slug
        items.append(
            CourseSwitcherItem(
                slug=entry.slug,
                label=label,
                title=title,
                is_active=(entry.slug == active_slug),
            )
        )
    return items


def _resolve_active_role(
    *,
    lang: str,
    admin_session: SessionPayload | None,
    course_session: SessionPayload | None,
) -> dict[str, str] | None:
    role: Role | None = None
    if admin_session is not None:
        role = admin_session.role
    elif course_session is not None:
        role = course_session.role
    if role is None:
        return None
    role_key = f"auth.role_{role.value.replace('-', '_')}"
    return {"value": role.value, "label": t(lang, role_key)}


def guess_asset_media_type(target: Path) -> str:
    """Return an explicit MIME type for local branding, runtime, and course assets."""
    suffix = target.suffix.lower()
    if suffix == ".svg":
        return "image/svg+xml"
    if suffix == ".ico":
        return "image/x-icon"
    if suffix == ".wasm":
        return "application/wasm"
    if suffix in {".js", ".mjs"}:
        return "text/javascript"
    if suffix == ".json":
        return "application/json"
    if suffix == ".csv":
        return "text/csv"
    guessed_type, _ = mimetypes.guess_type(target.name)
    return guessed_type or "application/octet-stream"


def serve_confined_asset(
    root: Path,
    rel_path: str | None,
    *,
    lang: str,
) -> FileResponse:
    """Serve a single asset strictly confined within ``root``.

    Returns ``404`` when unset or missing on disk, and ``403`` on dotfiles,
    invalid relative paths, traversal attempts, or escaping symlinks.
    """
    if not rel_path:
        raise HTTPException(status_code=404, detail=t(lang, "errors.asset_not_found"))

    resolved_root = root.resolve()
    try:
        safe_rel = validate_relative_path(rel_path)
    except (PathTraversalError, ValueError) as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc

    if safe_rel == "." or any(part.startswith(".") for part in PurePosixPath(safe_rel).parts):
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403"))

    try:
        target = resolve_safe_path(resolved_root, safe_rel, must_exist=False)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc

    if not target.is_relative_to(resolved_root):
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403"))
    if any(part.startswith(".") for part in target.relative_to(resolved_root).parts):
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403"))
    if not target.is_file():
        raise HTTPException(status_code=404, detail=t(lang, "errors.asset_not_found"))

    return FileResponse(path=target, media_type=guess_asset_media_type(target))
_IMG_SRC_RE = re.compile(
    r'(<img\b[^>]*?\bsrc=)(["\'])([^"\']+)\2',
    re.IGNORECASE,
)
_URI_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def rewrite_relative_image_urls(
    rendered_html: str,
    *,
    course_slug: str,
    doc_path: Path,
    course_root: Path,
) -> str:
    """Rewrite local relative ``<img src="...">`` URLs to ``/c/{slug}/assets/...``.

    Leaves absolute URLs (``http://``, ``https://``, ``data:``, ``//``, ``/``),
    fragments, dotfiles, and paths escaping ``course_root`` untouched.
    """
    root = course_root.resolve()
    doc_dir = doc_path.resolve().parent
    slug_segment = quote(course_slug, safe="")

    def _replace(match: re.Match[str]) -> str:
        prefix, quote_char, raw_src = match.group(1), match.group(2), match.group(3)
        unescaped = html_lib.unescape(raw_src).strip()
        if (
            not unescaped
            or unescaped.startswith(("/", "\\", "#"))
            or _URI_SCHEME_RE.match(unescaped)
        ):
            return match.group(0)

        suffix = ""
        path_part = unescaped
        for sep in ("#", "?"):
            if sep in path_part:
                path_part, rest = path_part.split(sep, 1)
                suffix = f"{sep}{rest}{suffix}"

        decoded = unquote(path_part)
        if not decoded or "\x00" in decoded:
            return match.group(0)

        candidate = (doc_dir / decoded).resolve()
        if candidate == root or not candidate.is_relative_to(root):
            return match.group(0)

        rel_posix = candidate.relative_to(root).as_posix()
        if any(part.startswith(".") for part in PurePosixPath(rel_posix).parts):
            return match.group(0)

        rewritten = f"/c/{slug_segment}/assets/{quote(rel_posix, safe='/')}{suffix}"
        escaped_url = html_lib.escape(rewritten, quote=True)
        return f"{prefix}{quote_char}{escaped_url}{quote_char}"

    return _IMG_SRC_RE.sub(_replace, rendered_html)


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


def build_render_labels(lang: str) -> RenderLabels:
    """Build localized Markdown renderer UI labels from the FR/EN i18n catalog."""
    return RenderLabels(
        copy=t(lang, "common.copy"),
        copied=t(lang, "common.copied"),
        copy_code=t(lang, "a11y.copy_code"),
        diagram=t(lang, "a11y.diagram"),
        alert_titles={
            "note": t(lang, "alerts.note"),
            "tip": t(lang, "alerts.tip"),
            "important": t(lang, "alerts.important"),
            "warning": t(lang, "alerts.warning"),
            "caution": t(lang, "alerts.caution"),
        },
    )


def require_course_and_manifest(
    state: AppState,
    slug: str,
) -> tuple[CourseEntry, CourseManifest]:
    """Return ``(course, manifest)`` or raise ``404`` / ``503``."""
    lang = state.config.platform.default_language
    course = state.config.get_course(slug)
    if course is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.course_not_found"))
    manifest = load_cached_manifest(state, course)
    if manifest is None:
        raise HTTPException(status_code=503, detail=t(lang, "catalog.manifest_error"))
    return course, manifest


def build_course_context(
    request: Request,
    course: CourseEntry,
    manifest: CourseManifest,
    perms: CoursePermissions,
    *,
    drip_matrix: dict[str, dict[str, bool]] | None = None,
) -> dict[str, Any]:
    """Return standard base-layout context values for course-scoped HTML pages."""
    state = get_state(request)
    course_session = get_course_session(request, course.slug)
    specs = build_session_drip_specs(manifest)
    drip_summary = (
        state.drip_repo.get_summary(course.slug, specs)
        if perms.can_view_course and specs
        else None
    )
    matrix: dict[str, dict[str, bool]]
    if drip_matrix is not None:
        matrix = drip_matrix
    elif perms.can_view_course and specs:
        matrix = state.drip_repo.get_matrix(course.slug)
    else:
        matrix = {}

    lang = manifest.language
    sidebar_sessions: list[SidebarSessionItem] = []
    for index, session in enumerate(manifest.sessions, start=1):
        badge = session.label or t(lang, "session.badge", index=index)
        configured = session.configured_content_types()
        session_matrix = matrix.get(session.id, {})
        unlocked_count = sum(1 for ct in configured if bool(session_matrix.get(ct, False)))
        sidebar_sessions.append(
            SidebarSessionItem(
                id=session.id,
                badge=badge,
                title=session.title,
                is_open=unlocked_count > 0,
                unlocked_count=unlocked_count,
                total_count=len(configured),
                has_slides="slides" in configured,
            )
        )

    resolved_theme = resolve_theme(
        state.config.platform.theme,
        manifest.theme,
        course_slug=course.slug,
        can_view_course_branding=perms.can_view_course,
    )
    return {
        "lang": lang,
        "course": course,
        "manifest": manifest,
        "course_slug": course.slug,
        "course_title": manifest.title,
        "course_accent": manifest.theme.accent,
        "theme": resolved_theme,
        "course_perms": perms,
        "course_session": course_session,
        "drip_summary": drip_summary,
        "sidebar_sessions": sidebar_sessions,
        "sidebar_default_collapsed": manifest.layout.sidebar_collapsed,
        "has_resources": manifest.has_resources(),
        "has_assessments": manifest.has_assessments(),
    }


PYODIDE_LOCAL_BASE_URL = "/runtime/pyodide/"
PYODIDE_WORKER_URL = "/static/js/pyodide-worker.js"


def resolve_notebook_runtime_urls(
    runtime_cfg: PythonRuntimeConfig,
) -> tuple[str | None, str | None]:
    """Return ``(runtime_base_url, worker_url)`` for the active Python Runtime mode."""
    if runtime_cfg.mode == "local":
        return (PYODIDE_LOCAL_BASE_URL, PYODIDE_WORKER_URL)
    if runtime_cfg.mode == "cdn":
        base_url = runtime_cfg.cdn_url or DEFAULT_PYODIDE_CDN_URL
        if not base_url.endswith("/"):
            base_url = f"{base_url}/"
        return (base_url, PYODIDE_WORKER_URL)
    return (None, None)


def build_notebook_mounted_files(
    course_slug: str,
    session_id: str,
    role: str,
    declared_files: Sequence[str],
) -> list[dict[str, str]]:
    """Build ``{path, url}`` entries for declared notebook ``files[]``."""
    slug_segment = quote(course_slug, safe="")
    session_segment = quote(session_id, safe="")
    return [
        {
            "path": rel_path,
            "url": (
                f"/c/{slug_segment}/session/{session_segment}"
                f"/notebook/{role}/files/{quote(rel_path, safe='/')}"
            ),
        }
        for rel_path in declared_files
    ]


def build_notebook_config_payload(
    *,
    notebook_doc: NotebookDocument,
    mode: str,
    allow_pypi: bool,
    packages: tuple[str, ...] | list[str],
    course_slug: str,
    session_id: str,
    role: str,
    download_original_url: str,
    export_filename: str,
    lang: str,
    runtime_base_url: str | None = None,
    worker_url: str | None = None,
    files: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the JSON contract consumed by ``<script type="application/json" data-notebook-config>``."""
    return {
        "mode": mode,
        "runtimeBaseUrl": runtime_base_url,
        "workerUrl": worker_url,
        "allowPypi": allow_pypi,
        "packages": list(packages),
        "files": list(files) if files is not None else [],
        "courseSlug": course_slug,
        "sessionId": session_id,
        "role": role,
        "sourceSha256": notebook_doc.source_sha256,
        "language": notebook_doc.language,
        "kernelDisplayName": notebook_doc.kernel_display_name or notebook_doc.language,
        "downloadOriginalUrl": download_original_url,
        "exportFilename": export_filename,
        "cells": notebook_doc.to_config_cells(),
        "strings": {
            "titleLab": t(lang, "notebook.title_lab"),
            "titleSolution": t(lang, "notebook.title_solution"),
            "downloadOriginal": t(lang, "notebook.download_original"),
            "cellCountOne": t(lang, "notebook.cell_count_one"),
            "cellCountMany": t(lang, "notebook.cell_count_many"),
            "cellLocked": t(lang, "notebook.cell_locked"),
            "outputLabel": t(lang, "notebook.output_label"),
            "outputStderr": t(lang, "notebook.output_stderr"),
            "outputError": t(lang, "notebook.output_error"),
            "disabledNoticeTitle": t(lang, "notebook.disabled_notice_title"),
            "disabledNoticeBody": t(lang, "notebook.disabled_notice_body"),
            "addCell": t(lang, "notebook.add_cell"),
            "addCellBelow": t(lang, "notebook.add_cell_below"),
            "deleteCell": t(lang, "notebook.delete_cell"),
            "resetCell": t(lang, "notebook.reset_cell"),
            "resetNotebook": t(lang, "notebook.reset_notebook"),
            "clearOutputs": t(lang, "notebook.clear_outputs"),
            "outputsCleared": t(lang, "notebook.outputs_cleared"),
            "resetConfirmTitle": t(lang, "notebook.reset_confirm_title"),
            "resetConfirmBody": t(lang, "notebook.reset_confirm_body"),
            "resetConfirmCancel": t(lang, "notebook.reset_confirm_cancel"),
            "resetConfirmAction": t(lang, "notebook.reset_confirm_action"),
            "resetCellConfirmTitle": t(lang, "notebook.reset_cell_confirm_title"),
            "resetCellConfirmBody": t(lang, "notebook.reset_cell_confirm_body"),
            "resetCellConfirmAction": t(lang, "notebook.reset_cell_confirm_action"),
            "exportNotebook": t(lang, "notebook.export_notebook"),
            "exportDraft": t(lang, "notebook.export_draft"),
            "conflictTitle": t(lang, "notebook.conflict_title"),
            "conflictBody": t(lang, "notebook.conflict_body"),
            "conflictLoadNew": t(lang, "notebook.conflict_load_new"),
            "conflictLoadedNew": t(lang, "notebook.conflict_loaded_new"),
            "runCell": t(lang, "notebook.run_cell"),
            "runAll": t(lang, "notebook.run_all"),
            "restartKernel": t(lang, "notebook.restart_kernel"),
            "statusIdle": t(lang, "notebook.status_idle"),
            "statusLoading": t(lang, "notebook.status_loading"),
            "statusReady": t(lang, "notebook.status_ready"),
            "statusRunning": t(lang, "notebook.status_running"),
            "statusError": t(lang, "notebook.status_error"),
            "editorLabel": t(lang, "notebook.editor_label"),
            "temporaryCell": t(lang, "notebook.temporary_cell"),
            "modifiedBadge": t(lang, "notebook.modified_badge"),
            "escapeHint": t(lang, "notebook.escape_hint"),
            "cellResetDone": t(lang, "notebook.cell_reset_done"),
            "notebookResetDone": t(lang, "notebook.notebook_reset_done"),
            "cellAdded": t(lang, "notebook.cell_added"),
            "cellDeleted": t(lang, "notebook.cell_deleted"),
            "draftRestored": t(lang, "notebook.draft_restored"),
            "draftExported": t(lang, "notebook.draft_exported"),
            "notebookExported": t(lang, "notebook.notebook_exported"),
            "outputImageAlt": t(lang, "notebook.output_image_alt"),
            "executionCountEmpty": t(lang, "notebook.execution_count_empty"),
            "cellRaw": t(lang, "notebook.cell_raw"),
            "startPython": t(lang, "notebook.start_python"),
            "statusLoadingPyodide": t(lang, "notebook.status_loading_pyodide"),
            "statusInstallingPackages": t(lang, "notebook.status_installing_packages"),
            "statusMountingFiles": t(lang, "notebook.status_mounting_files"),
            "statusRestarting": t(lang, "notebook.status_restarting"),
            "statusErrorInit": t(lang, "notebook.status_error_init"),
            "runtimeNotInitialized": t(lang, "notebook.runtime_not_initialized"),
            "inputUnsupported": t(lang, "notebook.input_unsupported"),
            "packageErrorLocal": t(lang, "notebook.package_error_local"),
            "packageErrorPypiDisabled": t(lang, "notebook.package_error_pypi_disabled"),
            "mountFileError": t(lang, "notebook.mount_file_error"),
        },
    }


def serialize_notebook_config_json(payload: Mapping[str, Any]) -> str:
    """Serialize JSON safely for embedding inside a ``<script type="application/json">`` element."""
    raw = json.dumps(payload, ensure_ascii=False)
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def render_template(
    request: Request,
    template_name: str,
    context: dict[str, Any],
    *,
    status_code: int = 200,
    needs_mermaid: bool = False,
    needs_katex: bool = False,
    needs_notebook: bool = False,
) -> HTMLResponse:
    """Render a Jinja2 template with consistent PolyMD base layout context."""
    state = get_state(request)
    templates = get_templates(request)
    lang = context.get("lang") or state.config.platform.default_language
    admin_session = context.get("admin_session", get_admin_session(request))
    course_session = context.get("course_session")
    course_slug = context.get("course_slug")
    resolved_theme = context.get("theme") or resolve_theme(state.config.platform.theme)
    merged: dict[str, Any] = {
        "lang": lang,
        "platform": state.config.platform,
        "theme": resolved_theme,
        "course_accent": resolved_theme.accent,
        "admin_session": admin_session,
        "course_session": course_session,
        "active_role": _resolve_active_role(
            lang=lang,
            admin_session=admin_session,
            course_session=course_session,
        ),
        "course_switcher": build_course_switcher(state, active_slug=course_slug),
        "course_slug": None,
        "course_title": None,
        "drip_summary": None,
        "current_path": request.url.path,
        "needs_mermaid": needs_mermaid,
        "needs_katex": needs_katex,
        "needs_notebook": needs_notebook,
        **context,
    }
    return templates.TemplateResponse(request, template_name, merged, status_code=status_code)
