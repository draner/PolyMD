"""Platform super-admin console, Course teacher console, admin APIs, and push webhooks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, cast

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from polymd.auth import COURSE_COOKIE_PREFIX, Role, decode_session_cookie
from polymd.config import CourseEntry, CourseManifest
from polymd.db import CONTENT_TYPES, ContentType, DripSummary
from polymd.i18n import t
from polymd.sync import SyncResult, resolve_webhook_secret, verify_webhook_signature
from polymd.web.deps import (
    build_course_context,
    build_course_login_redirect,
    build_session_drip_specs,
    ensure_course_drip_defaults,
    get_admin_session,
    get_client_ip,
    get_course_permissions,
    get_state,
    invalidate_manifest,
    load_cached_manifest,
    render_template,
    require_course_and_manifest,
)

router = APIRouter()


@dataclass(frozen=True)
class AdminCourseRow:
    """View model for one course row in the global ``super-admin`` console."""

    slug: str
    title: str
    listed: bool
    access_mode: str
    source_type: str
    language: str
    status: str
    commit_sha: str | None
    last_synced_at: str | None
    last_error: str | None
    manifest_available: bool
    session_count: int
    submission_count: int


@dataclass(frozen=True)
class DripMatrixCell:
    """Single cell in the Course admin Drip Content matrix."""

    content_type: str
    configured: bool
    is_visible: bool


@dataclass(frozen=True)
class DripMatrixRow:
    """One Session row in the Course admin Drip Content matrix."""

    session_id: str
    badge: str
    title: str
    cells: tuple[DripMatrixCell, ...]


class DripToggleRequest(BaseModel):
    """Request payload for ``POST /api/c/{slug}/admin/toggle``."""

    model_config = ConfigDict(extra="ignore")

    session_id: str
    content_type: str
    is_visible: bool


def _serialize_drip_summary(summary: DripSummary) -> dict[str, Any]:
    return {
        "total": summary.total,
        "unlocked": summary.unlocked,
        "percentage": summary.percentage,
        "by_type": summary.by_type,
    }


def _serialize_sync_result(result: SyncResult) -> dict[str, Any]:
    return {
        "course_slug": result.course_slug,
        "source_type": result.source_type,
        "status": result.status,
        "commit_sha": result.commit_sha,
        "last_error": result.last_error,
        "synced_at": result.synced_at.isoformat() if result.synced_at is not None else None,
    }


def _has_any_valid_course_session(request: Request) -> bool:
    state = get_state(request)
    for cookie_name, token in request.cookies.items():
        if not cookie_name.startswith(COURSE_COOKIE_PREFIX):
            continue
        payload = decode_session_cookie(token, state.auth_secret_key)
        if payload is not None and payload.role in {Role.TEACHER, Role.DEMO, Role.STUDENT}:
            return True
    return False


def _require_super_admin_html(request: Request) -> Response | None:
    admin_session = get_admin_session(request)
    if admin_session is not None and admin_session.role is Role.SUPER_ADMIN:
        return None
    if _has_any_valid_course_session(request):
        state = get_state(request)
        lang = state.config.platform.default_language
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403"))
    return RedirectResponse(url="/login?next=/admin", status_code=303)


def _require_super_admin_api(request: Request) -> None:
    admin_session = get_admin_session(request)
    if admin_session is not None and admin_session.role is Role.SUPER_ADMIN:
        return
    state = get_state(request)
    lang = state.config.platform.default_language
    if _has_any_valid_course_session(request):
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403"))
    raise HTTPException(status_code=401, detail=t(lang, "errors.message_401"))


def _require_course_manager_api(request: Request, slug: str) -> CourseEntry:
    state = get_state(request)
    course = state.config.get_course(slug)
    if course is None:
        raise HTTPException(
            status_code=404,
            detail=t(state.config.platform.default_language, "errors.message_404"),
        )
    perms = get_course_permissions(request, course)
    manifest = load_cached_manifest(state, course)
    lang = manifest.language if manifest is not None else state.config.platform.default_language
    if perms.role is None:
        raise HTTPException(status_code=401, detail=t(lang, "errors.message_401"))
    if not perms.can_manage_course:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403"))
    return course


@router.get("/admin", response_model=None)
async def platform_admin_console(request: Request) -> Response:
    """Render the global ``super-admin`` console listing all registered Courses."""
    redirect = _require_super_admin_html(request)
    if redirect is not None:
        return redirect

    state = get_state(request)
    lang = state.config.platform.default_language
    sync_states = {rec.course_slug: rec for rec in state.sync_repo.list_states()}

    rows: list[AdminCourseRow] = []
    listed_count = 0
    unlisted_count = 0
    error_count = 0

    for course in state.config.courses:
        if course.listed:
            listed_count += 1
        else:
            unlisted_count += 1

        manifest = load_cached_manifest(state, course)
        sync_state = sync_states.get(course.slug)
        status = sync_state.status if sync_state is not None else "never"
        if status == "error":
            error_count += 1

        submissions = state.quiz_repo.list_submissions(course.slug)
        rows.append(
            AdminCourseRow(
                slug=course.slug,
                title=manifest.title if manifest is not None else course.slug,
                listed=course.listed,
                access_mode=course.access.mode,
                source_type=course.source.type,
                language=manifest.language if manifest is not None else lang,
                status=status,
                commit_sha=sync_state.commit_sha if sync_state is not None else None,
                last_synced_at=(
                    sync_state.last_synced_at.isoformat() if sync_state is not None else None
                ),
                last_error=sync_state.last_error if sync_state is not None else None,
                manifest_available=manifest is not None,
                session_count=len(manifest.sessions) if manifest is not None else 0,
                submission_count=len(submissions),
            )
        )

    return render_template(
        request,
        "admin_platform.html",
        {
            "lang": lang,
            "courses": rows,
            "metric_courses": len(rows),
            "metric_listed": listed_count,
            "metric_unlisted": unlisted_count,
            "metric_errors": error_count,
        },
    )


@router.post("/api/admin/sync/{slug}", response_class=JSONResponse)
async def platform_admin_sync(request: Request, slug: str) -> JSONResponse:
    """Trigger a serialized Course sync and invalidate its cached manifest."""
    _require_super_admin_api(request)
    state = get_state(request)
    course = state.config.get_course(slug)
    if course is None:
        raise HTTPException(
            status_code=404,
            detail=t(state.config.platform.default_language, "errors.message_404"),
        )

    result = await run_in_threadpool(state.sync_service.sync_course, course)
    invalidate_manifest(state, course.slug)
    return JSONResponse(status_code=200, content=_serialize_sync_result(result))


@router.post("/api/webhooks/sync/{slug}", response_class=JSONResponse)
async def webhook_sync(request: Request, slug: str) -> JSONResponse:
    """Verify a push webhook signature, enforce rate limits, and sync the Course."""
    state = get_state(request)
    lang = state.config.platform.default_language
    course = state.config.get_course(slug)
    if course is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.message_404"))

    payload_bytes = await request.body()
    client_ip = get_client_ip(request)
    rate_key = f"webhook:{course.slug}:{client_ip}"
    rate_result = state.webhook_limiter.check_and_record(rate_key)
    if not rate_result.allowed:
        return JSONResponse(
            status_code=429,
            content={"detail": t(lang, "errors.message_429")},
            headers={"Retry-After": str(rate_result.retry_after_seconds)},
        )

    secret = resolve_webhook_secret(course)
    if secret is None:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403"))

    if not verify_webhook_signature(secret, payload_bytes, request.headers):
        raise HTTPException(status_code=401, detail=t(lang, "errors.message_401"))

    result = await run_in_threadpool(state.sync_service.sync_course, course)
    invalidate_manifest(state, course.slug)
    return JSONResponse(status_code=200, content=_serialize_sync_result(result))


@router.get("/c/{slug}/admin", response_model=None)
async def course_admin_console(request: Request, slug: str) -> Response:
    """Render the Course-scoped instructor console (``teacher`` or ``super-admin``)."""
    state = get_state(request)
    course = state.config.get_course(slug)
    if course is None:
        raise HTTPException(
            status_code=404,
            detail=t(state.config.platform.default_language, "errors.message_404"),
        )

    perms = get_course_permissions(request, course)
    if perms.role is None:
        return build_course_login_redirect(request, course.slug)
    if not perms.can_manage_course:
        manifest = load_cached_manifest(state, course)
        lang = manifest.language if manifest is not None else state.config.platform.default_language
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403"))

    course, manifest = require_course_and_manifest(state, slug)
    lang = manifest.language
    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    specs = build_session_drip_specs(manifest)
    summary = state.drip_repo.get_summary(course.slug, specs)

    drip_rows: list[DripMatrixRow] = []
    for index, session in enumerate(manifest.sessions, start=1):
        configured = set(session.configured_content_types())
        session_map = matrix.get(session.id, {})
        badge = session.label or t(lang, "session.badge", index=index)
        cells = tuple(
            DripMatrixCell(
                content_type=ct,
                configured=ct in configured,
                is_visible=bool(session_map.get(ct, False)),
            )
            for ct in CONTENT_TYPES
        )
        drip_rows.append(
            DripMatrixRow(
                session_id=session.id,
                badge=badge,
                title=session.title,
                cells=cells,
            )
        )

    stats = state.quiz_repo.get_stats(course.slug)
    submissions = state.quiz_repo.list_submissions(course.slug)
    sync_state = state.sync_repo.get_state(course.slug)

    context = build_course_context(request, course, manifest, perms)
    context.update(
        {
            "content_types": CONTENT_TYPES,
            "drip_rows": drip_rows,
            "drip_summary": summary,
            "quiz_stats": stats,
            "submissions": submissions[:50],
            "sync_state": sync_state,
        }
    )
    return render_template(request, "admin_course.html", context)


@router.post("/api/c/{slug}/admin/toggle", response_class=JSONResponse)
async def course_admin_toggle(
    request: Request,
    slug: str,
    payload: DripToggleRequest,
) -> JSONResponse:
    """Toggle visibility for a single ``(session_id, content_type)`` cell."""
    _require_course_manager_api(request, slug)
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    lang = manifest.language

    session = manifest.get_session(payload.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.message_404"))
    if payload.content_type not in session.configured_content_types():
        raise HTTPException(status_code=400, detail=t(lang, "errors.message_400"))

    ensure_course_drip_defaults(state, course.slug, manifest)
    visible = state.drip_repo.set_visibility(
        course.slug,
        session.id,
        cast(ContentType, payload.content_type),
        payload.is_visible,
    )
    summary = state.drip_repo.get_summary(course.slug, build_session_drip_specs(manifest))
    return JSONResponse(
        status_code=200,
        content={
            "session_id": session.id,
            "content_type": payload.content_type,
            "is_visible": visible,
            "summary": _serialize_drip_summary(summary),
        },
    )


def _apply_bulk_preset(
    request: Request,
    slug: str,
    action: Literal["unlock-all", "lock-all", "exam-mode"],
) -> JSONResponse:
    _require_course_manager_api(request, slug)
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    specs = build_session_drip_specs(manifest)
    if action == "unlock-all":
        matrix = state.drip_repo.unlock_all(course.slug, specs)
    elif action == "lock-all":
        matrix = state.drip_repo.lock_all(course.slug, specs)
    else:
        matrix = state.drip_repo.set_exam_mode(course.slug, specs)
    summary = state.drip_repo.get_summary(course.slug, specs)
    return JSONResponse(
        status_code=200,
        content={
            "matrix": matrix,
            "summary": _serialize_drip_summary(summary),
        },
    )


@router.post("/api/c/{slug}/admin/unlock-all", response_class=JSONResponse)
async def course_admin_unlock_all(request: Request, slug: str) -> JSONResponse:
    """Unlock all configured Session Content Types for a Course."""
    return _apply_bulk_preset(request, slug, "unlock-all")


@router.post("/api/c/{slug}/admin/lock-all", response_class=JSONResponse)
async def course_admin_lock_all(request: Request, slug: str) -> JSONResponse:
    """Lock all configured Session Content Types for a Course."""
    return _apply_bulk_preset(request, slug, "lock-all")


@router.post("/api/c/{slug}/admin/exam-mode", response_class=JSONResponse)
async def course_admin_exam_mode(request: Request, slug: str) -> JSONResponse:
    """Enable Exam Mode: unlock only ``quiz`` items across all Sessions."""
    return _apply_bulk_preset(request, slug, "exam-mode")


@router.get("/api/c/{slug}/admin/drip/export", response_class=JSONResponse)
async def course_admin_drip_export(request: Request, slug: str) -> JSONResponse:
    """Export the Course Drip Content matrix as JSON."""
    course = _require_course_manager_api(request, slug)
    state = get_state(request)
    exported = state.drip_repo.export_json(course.slug)
    return JSONResponse(
        status_code=200,
        content=exported,
        headers={
            "Content-Disposition": f'attachment; filename="{course.slug}-drip-state.json"',
        },
    )


def _validate_drip_import_against_manifest(
    payload: dict[str, Any],
    manifest: CourseManifest,
) -> None:
    """Reject unknown ``session_id`` or unconfigured ``content_type`` entries before writes."""
    raw_matrix = payload.get("matrix", payload)
    if not isinstance(raw_matrix, dict):
        raise TypeError("Payload 'matrix' field must be a mapping.")
    for session_id, content_map in raw_matrix.items():
        if not isinstance(session_id, str):
            raise TypeError("Session ID must be a string.")
        session_cfg = manifest.get_session(session_id)
        if session_cfg is None:
            raise ValueError(f"Unknown session_id {session_id!r}.")
        if not isinstance(content_map, dict):
            raise TypeError(f"Entry for session {session_id!r} must be a mapping.")
        configured = set(session_cfg.configured_content_types())
        for content_type in content_map:
            if not isinstance(content_type, str) or content_type not in configured:
                raise ValueError(
                    f"Content type {content_type!r} is not configured for session {session_id!r}."
                )


@router.post("/api/c/{slug}/admin/drip/import", response_class=JSONResponse)
async def course_admin_drip_import(
    request: Request,
    slug: str,
    payload: dict[str, Any],
) -> JSONResponse:
    """Import a Drip Content matrix JSON payload strictly scoped to ``slug``."""
    _require_course_manager_api(request, slug)
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    try:
        _validate_drip_import_against_manifest(payload, manifest)
        matrix = state.drip_repo.import_json(course.slug, payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=400,
            detail=t(manifest.language, "admin.import_error"),
        ) from exc
    summary = state.drip_repo.get_summary(course.slug, build_session_drip_specs(manifest))
    return JSONResponse(
        status_code=200,
        content={
            "matrix": matrix,
            "summary": _serialize_drip_summary(summary),
        },
    )


@router.post("/api/c/{slug}/admin/sync", response_class=JSONResponse)
async def course_admin_sync(request: Request, slug: str) -> JSONResponse:
    """Trigger a serialized Course sync and invalidate its cached manifest."""
    course = _require_course_manager_api(request, slug)
    state = get_state(request)
    result = await run_in_threadpool(state.sync_service.sync_course, course)
    invalidate_manifest(state, course.slug)
    return JSONResponse(status_code=200, content=_serialize_sync_result(result))


@router.get("/api/c/{slug}/admin/quiz/export.csv")
async def course_admin_quiz_export_csv(
    request: Request,
    slug: str,
    quiz_id: str | None = None,
) -> Response:
    """Export Course quiz submissions as an RFC-4180 UTF-8 CSV download."""
    course = _require_course_manager_api(request, slug)
    state = get_state(request)
    csv_body = state.quiz_repo.export_csv(course.slug, quiz_id=quiz_id or None)
    return Response(
        content=csv_body.encode("utf-8"),
        status_code=200,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{course.slug}-quiz-submissions.csv"',
        },
    )
