"""Platform super-admin console, Course teacher console, admin APIs, and push webhooks."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, cast

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from polymd.auth import COURSE_COOKIE_PREFIX, Role, decode_session_cookie
from polymd.config import CourseEntry, CourseManifest, PathTraversalError, resolve_safe_path
from polymd.db import (
    CONTENT_TYPES,
    DEFAULT_AGGREGATION_POLICY,
    VALID_AGGREGATION_POLICIES,
    CohortReportEntry,
    ContentType,
    CourseAnalytics,
    DripSummary,
    QuizSpec,
    QuizSubmissionRecord,
    ScoreAggregationPolicy,
    build_course_analytics,
    question_sort_key,
    select_retained_submission,
    validate_aggregation_policy,
)
from polymd.i18n import t
from polymd.markdown import MarkdownError, parse_cohort_report, parse_quiz
from polymd.sync import SyncResult, resolve_webhook_secret, verify_webhook_signature
from polymd.web.deps import (
    build_course_context,
    build_course_login_redirect,
    build_render_labels,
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
from polymd.web.routes.quiz import FINAL_EXAM_QUIZ_ID

if TYPE_CHECKING:
    from polymd.web.app import AppState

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
    duration: str | None
    has_slides: bool
    cells: tuple[DripMatrixCell, ...]


class DripToggleRequest(BaseModel):
    """Request payload for ``POST /api/c/{slug}/admin/toggle``."""

    model_config = ConfigDict(extra="ignore")

    session_id: str
    content_type: str
    is_visible: bool


class DripSessionToggleRequest(BaseModel):
    """Request payload for ``POST /api/c/{slug}/admin/toggle-session``."""

    model_config = ConfigDict(extra="ignore")

    session_id: str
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


def _require_course_manager_api(
    request: Request,
    slug: str,
    *,
    forbidden_if_other_course_session: bool = False,
) -> CourseEntry:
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
        if forbidden_if_other_course_session and _has_any_valid_course_session(request):
            raise HTTPException(status_code=403, detail=t(lang, "errors.message_403"))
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


def _build_admin_js_labels(lang: str) -> dict[str, str]:
    """Build localized strings passed safely via ``data-i18n`` to ``admin-course.js``."""
    return {
        "drip_published": t(lang, "admin.drip_published"),
        "drip_hidden": t(lang, "admin.drip_hidden"),
        "drip_kpi_sub": t(lang, "admin.kpi_drip_sub"),
        "drip_pill_template": t(lang, "nav.drip_progress_pill"),
        "kpi_submissions_sub": t(lang, "admin.kpi_submissions_sub"),
        "analytics_avg_summary": t(lang, "admin.analytics_avg_summary"),
        "analytics_no_avg": t(lang, "admin.analytics_no_avg"),
        "quiz_archived_badge": t(lang, "admin.quiz_archived_badge"),
        "quiz_single_attempt_badge": t(lang, "admin.quiz_single_attempt_badge"),
        "quiz_median_label": t(lang, "admin.quiz_median_label"),
        "quiz_minmax_label": t(lang, "admin.quiz_minmax_label"),
        "quiz_distribution_heading": t(lang, "admin.quiz_distribution_heading"),
        "quiz_bucket_0_49": t(lang, "admin.quiz_bucket_0_49"),
        "quiz_bucket_50_74": t(lang, "admin.quiz_bucket_50_74"),
        "quiz_bucket_75_89": t(lang, "admin.quiz_bucket_75_89"),
        "quiz_bucket_90_100": t(lang, "admin.quiz_bucket_90_100"),
        "quiz_distractors_heading": t(lang, "admin.quiz_distractors_heading"),
        "quiz_correct_badge": t(lang, "admin.quiz_correct_badge"),
        "quiz_unanswered_label": t(lang, "admin.quiz_unanswered_label"),
        "quiz_no_attempts": t(lang, "admin.quiz_no_attempts"),
        "question_label": t(lang, "quiz.question_label"),
        "student_column": t(lang, "admin.student_column"),
        "gb_completed_col": t(lang, "admin.gb_completed_col"),
        "gb_avg_attempted_col": t(lang, "admin.gb_avg_attempted_col"),
        "gb_avg_all_col": t(lang, "admin.gb_avg_all_col"),
        "gb_cohort_col": t(lang, "admin.gb_cohort_col"),
        "gb_cohort_note": t(lang, "admin.gb_cohort_note"),
        "gb_no_students": t(lang, "admin.gb_no_students"),
        "archived_short": t(lang, "admin.archived_short"),
        "sub_filter_all": t(lang, "admin.sub_filter_all"),
        "sub_delete_button": t(lang, "admin.sub_delete_button"),
        "sub_delete_aria": t(lang, "admin.sub_delete_aria"),
        "sub_deleted": t(lang, "admin.sub_deleted"),
        "sub_delete_failed": t(lang, "admin.sub_delete_failed"),
        "no_submissions": t(lang, "admin.no_submissions"),
        "select_quiz_hint": t(lang, "admin.select_quiz_hint"),
        "toggle_updated": t(lang, "admin.toggle_updated"),
        "toggle_error": t(lang, "errors.message_400"),
        "import_success": t(lang, "admin.import_success"),
        "import_error": t(lang, "admin.import_error"),
        "policy_best": t(lang, "admin.policy_best"),
        "policy_latest": t(lang, "admin.policy_latest"),
        "policy_first": t(lang, "admin.policy_first"),
        "row_toggle_updated": t(lang, "admin.row_toggle_updated"),
        "row_publish": t(lang, "admin.row_publish"),
        "row_hide": t(lang, "admin.row_hide"),
        "sort_ascending": t(lang, "admin.sort_ascending"),
        "sort_descending": t(lang, "admin.sort_descending"),
        "sorted_announcement": t(lang, "admin.sorted_announcement"),
        "sort_by_aria": t(lang, "admin.sort_by_aria"),
        "select_quiz_aria": t(lang, "admin.select_quiz_aria"),
        "dismiss_label": t(lang, "admin.dismiss_label"),
        "sync_no_error": t(lang, "admin.sync_no_error"),
    }


_VALID_ADMIN_SECTIONS = ("drip", "analytics", "sync")
_VALID_ADMIN_TABS = ("quiz", "gradebook", "submissions")


def _resolve_admin_section_and_tab(
    raw_section: str | None,
    raw_tab: str | None,
) -> tuple[str, str]:
    section_val = (raw_section or "").strip().lower()
    tab_val = (raw_tab or "").strip().lower()
    active_tab = tab_val if tab_val in _VALID_ADMIN_TABS else "quiz"
    if section_val in _VALID_ADMIN_SECTIONS:
        active_section = section_val
    elif tab_val in _VALID_ADMIN_TABS:
        active_section = "analytics"
    else:
        active_section = "drip"
    return active_section, active_tab


@router.get("/c/{slug}/admin", response_model=None)
async def course_admin_console(
    request: Request,
    slug: str,
    aggregation: str = DEFAULT_AGGREGATION_POLICY,
    section: str | None = None,
    tab: str | None = None,
) -> Response:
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
    policy = _parse_aggregation_param(aggregation, lang=lang)
    active_section, active_tab = _resolve_admin_section_and_tab(section, tab)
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
                duration=session.duration,
                has_slides="slides" in configured,
                cells=cells,
            )
        )

    analytics, has_cohort_reports = _compute_course_analytics(
        state,
        course,
        manifest,
        policy=policy,
    )
    selected_quiz = analytics.quizzes[0] if analytics.quizzes else None
    selected_dist_max = (
        max([1, *selected_quiz.distribution.values()]) if selected_quiz is not None else 1
    )
    attempted_avgs = [
        row.avg_attempted_pct
        for row in analytics.gradebook_rows
        if row.avg_attempted_pct is not None
    ]
    global_avg_pct = (
        round(sum(attempted_avgs) / len(attempted_avgs), 2) if attempted_avgs else None
    )
    sync_state = state.sync_repo.get_state(course.slug)

    context = build_course_context(request, course, manifest, perms, drip_matrix=matrix)
    context.update(
        {
            "content_types": CONTENT_TYPES,
            "drip_rows": drip_rows,
            "drip_summary": summary,
            "analytics": analytics,
            "has_cohort_reports": has_cohort_reports,
            "aggregation_policy": policy,
            "aggregation_policies": VALID_AGGREGATION_POLICIES,
            "active_section": active_section,
            "active_tab": active_tab,
            "selected_quiz": selected_quiz,
            "selected_dist_max": selected_dist_max,
            "distribution_buckets": (
                ("0_49", t(lang, "admin.quiz_bucket_0_49")),
                ("50_74", t(lang, "admin.quiz_bucket_50_74")),
                ("75_89", t(lang, "admin.quiz_bucket_75_89")),
                ("90_100", t(lang, "admin.quiz_bucket_90_100")),
            ),
            "option_letters": ("A", "B", "C", "D"),
            "global_avg_pct": global_avg_pct,
            "submissions": analytics.submissions,
            "sync_state": sync_state,
            "admin_js_labels": _build_admin_js_labels(lang),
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


@router.post("/api/c/{slug}/admin/toggle-session", response_class=JSONResponse)
async def course_admin_toggle_session(
    request: Request,
    slug: str,
    payload: DripSessionToggleRequest,
) -> JSONResponse:
    """Atomically publish or hide all configured Content Types for one Session."""
    _require_course_manager_api(
        request,
        slug,
        forbidden_if_other_course_session=True,
    )
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    lang = manifest.language

    session = manifest.get_session(payload.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.message_404"))

    ensure_course_drip_defaults(state, course.slug, manifest)
    matrix = state.drip_repo.set_session_visibility(
        course.slug,
        session.id,
        session.configured_content_types(),
        payload.is_visible,
    )
    summary = state.drip_repo.get_summary(course.slug, build_session_drip_specs(manifest))
    return JSONResponse(
        status_code=200,
        content={
            "session_id": session.id,
            "is_visible": bool(payload.is_visible),
            "matrix": matrix,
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


def _parse_aggregation_param(
    raw: str | None,
    *,
    lang: str,
) -> ScoreAggregationPolicy:
    candidate = raw if raw not in (None, "") else DEFAULT_AGGREGATION_POLICY
    try:
        return validate_aggregation_policy(candidate)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=t(lang, "errors.message_400")) from exc


def _resolve_quiz_title(
    state: AppState,
    course: CourseEntry,
    rel_path: str,
    fallback: str,
) -> str:
    try:
        course_root = state.sync_service.resolve_course_root(course)
        safe_path = resolve_safe_path(course_root, rel_path, must_exist=True)
        quiz_doc = parse_quiz(safe_path, course_root=course_root, strict=False)
    except (PathTraversalError, FileNotFoundError, MarkdownError, OSError):
        return fallback
    return quiz_doc.title or fallback


def _load_configured_quizzes(
    state: AppState,
    course: CourseEntry,
    manifest: CourseManifest,
) -> list[QuizSpec]:
    specs: list[QuizSpec] = []
    for session in manifest.sessions:
        if session.quiz:
            title = _resolve_quiz_title(state, course, session.quiz, session.title)
            specs.append(QuizSpec(quiz_id=session.id, title=title))
    if manifest.assessments is not None and manifest.assessments.final_exam:
        fallback = t(manifest.language, "quiz.final_exam_heading")
        title = _resolve_quiz_title(state, course, manifest.assessments.final_exam, fallback)
        specs.append(QuizSpec(quiz_id=FINAL_EXAM_QUIZ_ID, title=title))
    return specs


def _load_cohort_report_entries(
    state: AppState,
    course: CourseEntry,
    manifest: CourseManifest,
) -> list[CohortReportEntry]:
    if manifest.assessments is None or manifest.assessments.reports is None:
        return []
    try:
        course_root = state.sync_service.resolve_course_root(course)
        safe_dir = resolve_safe_path(
            course_root, manifest.assessments.reports.dir, must_exist=True
        )
        doc = parse_cohort_report(
            safe_dir,
            course_root,
            render_labels=build_render_labels(manifest.language),
        )
    except (PathTraversalError, FileNotFoundError, MarkdownError, OSError):
        return []
    return [
        CohortReportEntry(
            report_id=report.id,
            team_name=report.name,
            members=report.members,
            final_score=report.final_score,
        )
        for report in doc.reports
    ]


_CSV_DELIMITERS: dict[str, str] = {"comma": ",", "semicolon": ";"}
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_SAFE_FILENAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def _parse_delimiter_param(raw: str, *, lang: str) -> str:
    delimiter = _CSV_DELIMITERS.get(raw)
    if delimiter is None:
        raise HTTPException(status_code=400, detail=t(lang, "errors.message_400"))
    return delimiter


def _csv_safe(value: Any) -> Any:
    if isinstance(value, str) and value.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def _render_csv_response(
    *,
    header: list[str],
    rows: list[list[Any]],
    filename: str,
    delimiter: str,
    bom: bool,
) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=delimiter, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([_csv_safe(cell) for cell in row])
    text = f"\ufeff{buffer.getvalue()}" if bom else buffer.getvalue()
    return Response(
        content=text.encode("utf-8"),
        status_code=200,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


def _compute_course_analytics(
    state: AppState,
    course: CourseEntry,
    manifest: CourseManifest,
    *,
    policy: ScoreAggregationPolicy,
) -> tuple[CourseAnalytics, bool]:
    submissions = state.quiz_repo.list_submissions(course.slug)
    configured_quizzes = _load_configured_quizzes(state, course, manifest)
    cohort_entries = _load_cohort_report_entries(state, course, manifest)
    analytics = build_course_analytics(
        course.slug,
        submissions,
        configured_quizzes,
        policy=policy,
        cohort_reports=cohort_entries,
    )
    return analytics, bool(cohort_entries)


def _build_analytics_payload(
    analytics: CourseAnalytics,
    *,
    quiz_id_filter: str | None,
) -> dict[str, Any]:
    raw = analytics.to_dict()
    quizzes = (
        [q for q in raw["quizzes"] if q["quiz_id"] == quiz_id_filter]
        if quiz_id_filter
        else raw["quizzes"]
    )
    submissions = (
        [s for s in raw["submissions"] if s["quiz_id"] == quiz_id_filter]
        if quiz_id_filter
        else raw["submissions"]
    )
    return {
        "course_slug": analytics.course_slug,
        "aggregation": analytics.policy,
        "quiz_id_filter": quiz_id_filter,
        "summary": {
            "total_submissions": analytics.total_submissions,
            "distinct_students": analytics.distinct_students,
            "active_quiz_count": analytics.total_active_quizzes,
            "archived_quiz_count": analytics.archived_quiz_count,
        },
        "quizzes": quizzes,
        "gradebook": {
            "quizzes": raw["gradebook_columns"],
            "rows": raw["gradebook"],
        },
        "submissions": submissions,
    }


@router.get("/api/c/{slug}/admin/analytics", response_class=JSONResponse)
async def course_admin_analytics(
    request: Request,
    slug: str,
    aggregation: str = DEFAULT_AGGREGATION_POLICY,
    quiz_id: str | None = None,
) -> JSONResponse:
    """Return structured per-quiz and Gradebook analytics under a Score Aggregation Policy."""
    course = _require_course_manager_api(
        request,
        slug,
        forbidden_if_other_course_session=True,
    )
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, course.slug)
    policy = _parse_aggregation_param(aggregation, lang=manifest.language)
    quiz_id_filter = quiz_id.strip() if quiz_id and quiz_id.strip() else None
    analytics, _ = _compute_course_analytics(state, course, manifest, policy=policy)
    return JSONResponse(
        status_code=200,
        content=_build_analytics_payload(analytics, quiz_id_filter=quiz_id_filter),
    )


@router.get("/api/c/{slug}/admin/export/gradebook.csv")
async def course_admin_export_gradebook_csv(
    request: Request,
    slug: str,
    aggregation: str = DEFAULT_AGGREGATION_POLICY,
    delimiter: str = "comma",
    bom: bool = False,
) -> Response:
    """Export the Course Gradebook matrix as a spreadsheet-ready UTF-8 CSV download."""
    course = _require_course_manager_api(
        request,
        slug,
        forbidden_if_other_course_session=True,
    )
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, course.slug)
    policy = _parse_aggregation_param(aggregation, lang=manifest.language)
    delim_char = _parse_delimiter_param(delimiter, lang=manifest.language)
    analytics, has_cohort_reports = _compute_course_analytics(
        state, course, manifest, policy=policy
    )

    header = ["student_name", "student_key"]
    for col in analytics.gradebook_columns:
        header.extend([f"{col.quiz_id}_score", f"{col.quiz_id}_pct"])
    header.extend(["completed", "total_active", "avg_attempted_pct", "avg_all_pct"])
    if has_cohort_reports:
        header.append("cohort_report_score")

    rows: list[list[Any]] = []
    for row in analytics.gradebook_rows:
        csv_row: list[Any] = [row.student_name, row.student_key]
        for col in analytics.gradebook_columns:
            cell = row.scores.get(col.quiz_id)
            if cell is not None:
                csv_row.extend([cell.score, cell.percentage])
            else:
                csv_row.extend(["", ""])
        csv_row.extend(
            [
                row.completed,
                row.total_active,
                row.avg_attempted_pct if row.avg_attempted_pct is not None else "",
                row.avg_all_pct,
            ]
        )
        if has_cohort_reports:
            csv_row.append(
                row.cohort_report_score if row.cohort_report_score is not None else ""
            )
        rows.append(csv_row)

    return _render_csv_response(
        header=header,
        rows=rows,
        filename=f"{course.slug}-gradebook.csv",
        delimiter=delim_char,
        bom=bom,
    )


@router.get("/api/c/{slug}/admin/export/quiz.csv")
async def course_admin_export_quiz_csv(
    request: Request,
    slug: str,
    quiz_id: str = "",
    aggregation: str | None = None,
    delimiter: str = "comma",
    bom: bool = False,
) -> Response:
    """Export detailed per-submission CSV for one quiz with one column pair per question."""
    course = _require_course_manager_api(
        request,
        slug,
        forbidden_if_other_course_session=True,
    )
    state = get_state(request)
    manifest = load_cached_manifest(state, course)
    lang = manifest.language if manifest is not None else state.config.platform.default_language

    target_quiz_id = quiz_id.strip()
    if not target_quiz_id:
        raise HTTPException(status_code=400, detail=t(lang, "errors.message_400"))

    delim_char = _parse_delimiter_param(delimiter, lang=lang)
    policy: ScoreAggregationPolicy | None = None
    if aggregation not in (None, ""):
        policy = _parse_aggregation_param(aggregation, lang=lang)

    records = state.quiz_repo.list_submissions(course.slug, quiz_id=target_quiz_id)
    if policy is not None and records:
        by_student: dict[str, list[QuizSubmissionRecord]] = {}
        for rec in records:
            by_student.setdefault(rec.student_key, []).append(rec)
        retained = [
            select_retained_submission(attempts, policy)
            for attempts in by_student.values()
        ]
        records = sorted(
            retained,
            key=lambda r: (r.submitted_at, r.id),
            reverse=True,
        )

    question_keys: set[str] = set()
    for rec in records:
        raw_correct = rec.answers_json.get("correct")
        raw_selected = rec.answers_json.get("selected")
        if isinstance(raw_correct, dict):
            question_keys.update(str(k) for k in raw_correct)
        if isinstance(raw_selected, dict):
            question_keys.update(str(k) for k in raw_selected)
    ordered_questions = sorted(question_keys, key=question_sort_key)

    header = [
        "id",
        "course_slug",
        "quiz_id",
        "student_name",
        "student_key",
        "is_single_attempt",
        "score",
        "total",
        "percentage",
        "ip_address",
        "submitted_at",
    ]
    for q_key in ordered_questions:
        header.extend([f"Q{q_key}_answer", f"Q{q_key}_correct"])

    rows: list[list[Any]] = []
    for rec in records:
        selected_map = rec.answers_json.get("selected")
        correct_map = rec.answers_json.get("correct")
        selected = selected_map if isinstance(selected_map, dict) else {}
        correct = correct_map if isinstance(correct_map, dict) else {}
        csv_row: list[Any] = [
            rec.id,
            rec.course_slug,
            rec.quiz_id,
            rec.student_name,
            rec.student_key,
            "true" if rec.is_single_attempt else "false",
            rec.score,
            rec.total,
            rec.percentage,
            rec.ip_address or "",
            rec.submitted_at.isoformat(),
        ]
        for q_key in ordered_questions:
            raw_ans = selected.get(q_key)
            ans_val = str(raw_ans).strip().upper() if raw_ans is not None else ""
            if q_key in correct:
                corr_val = "true" if bool(correct[q_key]) else "false"
            else:
                corr_val = ""
            csv_row.extend([ans_val, corr_val])
        rows.append(csv_row)

    safe_quiz_slug = _SAFE_FILENAME_RE.sub("_", target_quiz_id).strip("_") or "quiz"
    return _render_csv_response(
        header=header,
        rows=rows,
        filename=f"{course.slug}-quiz-{safe_quiz_slug}.csv",
        delimiter=delim_char,
        bom=bom,
    )


@router.get("/api/c/{slug}/admin/export/analytics.json", response_class=JSONResponse)
async def course_admin_export_analytics_json(
    request: Request,
    slug: str,
    aggregation: str = DEFAULT_AGGREGATION_POLICY,
    quiz_id: str | None = None,
) -> JSONResponse:
    """Export structured Course analytics and Gradebook data as a JSON attachment."""
    course = _require_course_manager_api(
        request,
        slug,
        forbidden_if_other_course_session=True,
    )
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, course.slug)
    policy = _parse_aggregation_param(aggregation, lang=manifest.language)
    quiz_id_filter = quiz_id.strip() if quiz_id and quiz_id.strip() else None
    analytics, _ = _compute_course_analytics(state, course, manifest, policy=policy)
    return JSONResponse(
        status_code=200,
        content=_build_analytics_payload(analytics, quiz_id_filter=quiz_id_filter),
        headers={
            "Content-Disposition": f'attachment; filename="{course.slug}-analytics.json"',
        },
    )


@router.delete("/api/c/{slug}/admin/submissions/{submission_id}", response_class=JSONResponse)
async def course_admin_delete_submission(
    request: Request,
    slug: str,
    submission_id: int,
) -> JSONResponse:
    """Delete a single Quiz Submission strictly scoped to ``slug``."""
    course = _require_course_manager_api(
        request,
        slug,
        forbidden_if_other_course_session=True,
    )
    state = get_state(request)
    manifest = load_cached_manifest(state, course)
    lang = manifest.language if manifest is not None else state.config.platform.default_language
    deleted = state.quiz_repo.delete_submission(course.slug, submission_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=t(lang, "errors.message_404"))
    return JSONResponse(
        status_code=200,
        content={
            "deleted": True,
            "submission_id": submission_id,
            "course_slug": course.slug,
        },
    )
