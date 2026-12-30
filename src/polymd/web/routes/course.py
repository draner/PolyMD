"""Course-scoped HTML routes: login, course home, and unified session view."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from polymd.auth import (
    Role,
    course_cookie_name,
    create_session_token,
    is_safe_redirect_url,
    resolve_cookie_attributes,
    verify_course_password,
)
from polymd.config import CourseEntry, CourseManifest, PathTraversalError, resolve_safe_path
from polymd.i18n import t
from polymd.markdown import (
    LessonDocument,
    MarkdownError,
    QuizDocument,
    SolutionDocument,
    parse_lesson,
    parse_quiz,
    parse_solution,
)
from polymd.web.deps import (
    build_course_context,
    build_course_login_redirect,
    build_session_drip_specs,
    ensure_course_drip_defaults,
    get_client_ip,
    get_course_permissions,
    get_state,
    render_template,
    require_course_and_manifest,
)

router = APIRouter()


@dataclass(frozen=True)
class SessionContentChip:
    """Availability badge for a single configured Content Type on Course home."""

    content_type: str
    label: str
    is_visible: bool


@dataclass(frozen=True)
class SessionCardView:
    """View model for one Session entry on ``GET /c/{slug}``."""

    id: str
    badge: str
    title: str
    subtitle: str
    duration: str
    items: tuple[SessionContentChip, ...]


@dataclass(frozen=True)
class SessionTabView:
    """View model for a configured tab on ``GET /c/{slug}/session/{session_id}``."""

    content_type: str
    label: str
    is_active: bool
    is_visible: bool
    is_locked: bool


@dataclass(frozen=True)
class SessionLinkView:
    """Previous/next session navigation link."""

    id: str
    badge: str
    title: str


def _render_course_login(
    request: Request,
    course: CourseEntry,
    manifest: CourseManifest,
    *,
    next_url: str = "",
    error_message: str | None = None,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> HTMLResponse:
    lang = manifest.language
    subtitle_key = (
        "auth.course_login_subtitle_password"
        if course.access.mode == "password"
        else "auth.course_login_subtitle_public"
    )
    safe_next = next_url if is_safe_redirect_url(next_url) else ""
    response = render_template(
        request,
        "login.html",
        {
            "lang": lang,
            "course_slug": course.slug,
            "course_title": manifest.title,
            "course_accent": manifest.theme.accent,
            "login_target_title": manifest.title,
            "login_heading": t(lang, "auth.course_login_title", title=manifest.title),
            "login_subtitle": t(lang, subtitle_key),
            "form_action": f"/c/{course.slug}/login",
            "next_url": safe_next,
            "error_message": error_message,
        },
        status_code=status_code,
    )
    if headers:
        for key, value in headers.items():
            response.headers[key] = value
    return response


@router.get("/c/{slug}/login", response_class=HTMLResponse)
async def course_login_form(request: Request, slug: str, next: str = "") -> HTMLResponse:
    """Render course login form for both ``password`` and ``public`` courses."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    return _render_course_login(request, course, manifest, next_url=next)


@router.post("/c/{slug}/login", response_model=None)
async def course_login_submit(
    request: Request,
    slug: str,
    password: str = Form(default=""),
    next: str = Form(default=""),
) -> Response:
    """Authenticate a course-scoped ``teacher``, ``demo``, or ``student`` session."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    lang = manifest.language
    client_ip = get_client_ip(request)
    rate_key = f"course:{course.slug}:{client_ip}"

    rate_result = state.login_limiter.check_and_record(rate_key)
    if not rate_result.allowed:
        return _render_course_login(
            request,
            course,
            manifest,
            next_url=next,
            error_message=t(lang, "auth.rate_limited", seconds=rate_result.retry_after_seconds),
            status_code=429,
            headers={"Retry-After": str(rate_result.retry_after_seconds)},
        )

    lockout_result = state.login_lockout.check(rate_key)
    if not lockout_result.allowed:
        return _render_course_login(
            request,
            course,
            manifest,
            next_url=next,
            error_message=t(lang, "auth.locked_out", seconds=lockout_result.retry_after_seconds),
            status_code=429,
            headers={"Retry-After": str(lockout_result.retry_after_seconds)},
        )

    role = verify_course_password(password, course)
    if role is None:
        failure_result = state.login_lockout.record_failure(rate_key)
        if not failure_result.allowed:
            return _render_course_login(
                request,
                course,
                manifest,
                next_url=next,
                error_message=t(
                    lang,
                    "auth.locked_out",
                    seconds=failure_result.retry_after_seconds,
                ),
                status_code=429,
                headers={"Retry-After": str(failure_result.retry_after_seconds)},
            )
        return _render_course_login(
            request,
            course,
            manifest,
            next_url=next,
            error_message=t(lang, "auth.invalid_password"),
            status_code=401,
        )

    state.login_lockout.reset(rate_key)
    token = create_session_token(
        role,
        state.auth_secret_key,
        course_slug=course.slug,
    )
    attrs = resolve_cookie_attributes(
        cookie_secure=state.settings.cookie_secure,
        env=state.settings.env,
        headers=request.headers,
    )
    target = next if is_safe_redirect_url(next) else f"/c/{course.slug}"
    redirect = RedirectResponse(url=target, status_code=303)
    redirect.set_cookie(
        key=course_cookie_name(course.slug),
        value=token,
        httponly=attrs.httponly,
        samesite=attrs.samesite,
        secure=attrs.secure,
        path=attrs.path,
    )
    return redirect


@router.get("/c/{slug}", response_model=None)
async def course_home(request: Request, slug: str) -> Response:
    """Render the course home page with lazy Drip Content init and session timeline."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    specs = build_session_drip_specs(manifest)
    summary = state.drip_repo.get_summary(course.slug, specs)
    lang = manifest.language

    session_cards: list[SessionCardView] = []
    for index, session in enumerate(manifest.sessions, start=1):
        badge = session.label or t(lang, "session.badge", index=index)
        session_matrix = matrix.get(session.id, {})
        items = tuple(
            SessionContentChip(
                content_type=ct,
                label=t(lang, f"session.tab_{ct}"),
                is_visible=bool(session_matrix.get(ct, False)),
            )
            for ct in session.configured_content_types()
        )
        session_cards.append(
            SessionCardView(
                id=session.id,
                badge=badge,
                title=session.title,
                subtitle=session.subtitle,
                duration=session.duration,
                items=items,
            )
        )

    role_banner: str | None = None
    if perms.role is Role.DEMO:
        role_banner = t(lang, "course.demo_banner")
    elif perms.role in {Role.TEACHER, Role.SUPER_ADMIN}:
        role_banner = t(lang, "course.teacher_banner")

    context = build_course_context(request, course, manifest, perms)
    context.update(
        {
            "drip_summary": summary,
            "session_cards": session_cards,
            "role_banner": role_banner,
        }
    )
    return render_template(request, "course_home.html", context)


def _load_markdown_doc(
    course_root_path: object,
    rel_path: str,
    *,
    kind: str,
) -> LessonDocument | SolutionDocument:
    from pathlib import Path

    assert isinstance(course_root_path, Path)
    safe_path = resolve_safe_path(course_root_path, rel_path, must_exist=True)
    if kind == "solution":
        return parse_solution(safe_path, course_root_path)
    return parse_lesson(safe_path, course_root_path)


@router.get("/c/{slug}/session/{session_id}", response_model=None)
async def session_view(
    request: Request,
    slug: str,
    session_id: str,
    tab: str | None = None,
) -> Response:
    """Render unified tabbed Session view with ARIA tabs and Drip Content gating."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    session = manifest.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    configured = session.configured_content_types()
    lang = manifest.language

    session_index = 1
    for idx, candidate in enumerate(manifest.sessions, start=1):
        if candidate.id == session.id:
            session_index = idx
            break
    session_badge = session.label or t(lang, "session.badge", index=session_index)

    prev_session: SessionLinkView | None = None
    next_session: SessionLinkView | None = None
    if session_index > 1:
        prev_cfg = manifest.sessions[session_index - 2]
        prev_session = SessionLinkView(
            id=prev_cfg.id,
            badge=prev_cfg.label or t(lang, "session.badge", index=session_index - 1),
            title=prev_cfg.title,
        )
    if session_index < len(manifest.sessions):
        next_cfg = manifest.sessions[session_index]
        next_session = SessionLinkView(
            id=next_cfg.id,
            badge=next_cfg.label or t(lang, "session.badge", index=session_index + 1),
            title=next_cfg.title,
        )

    active_tab: str | None = None
    if configured:
        active_tab = tab if (tab is not None and tab in configured) else configured[0]

    session_matrix = matrix.get(session.id, {})
    tabs: list[SessionTabView] = []
    for ct in configured:
        raw_visible = bool(session_matrix.get(ct, False))
        tabs.append(
            SessionTabView(
                content_type=ct,
                label=t(lang, f"session.tab_{ct}"),
                is_active=(ct == active_tab),
                is_visible=raw_visible,
                is_locked=(not raw_visible and not perms.can_bypass_drip),
            )
        )

    lesson_doc: LessonDocument | None = None
    solution_doc: SolutionDocument | None = None
    quiz_doc: QuizDocument | None = None
    course_root = state.sync_service.resolve_course_root(course)

    def _is_unlocked(ct: str) -> bool:
        return bool(session_matrix.get(ct, False)) or perms.can_bypass_drip

    try:
        if active_tab == "lesson" and session.lesson is not None and _is_unlocked("lesson"):
            parsed = _load_markdown_doc(course_root, session.lesson, kind="lesson")
            assert isinstance(parsed, LessonDocument)
            lesson_doc = parsed
        elif (
            active_tab == "solution"
            and session.solution is not None
            and _is_unlocked("solution")
        ):
            parsed = _load_markdown_doc(course_root, session.solution, kind="solution")
            assert isinstance(parsed, SolutionDocument)
            solution_doc = parsed
        elif active_tab == "quiz" and session.quiz is not None and _is_unlocked("quiz"):
            safe_quiz_path = resolve_safe_path(course_root, session.quiz, must_exist=True)
            quiz_doc = parse_quiz(safe_quiz_path, course_root=course_root, strict=False)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail="Access denied") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session document not found") from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail="Document parsing error") from exc

    role_banner: str | None = None
    if active_tab is not None and not bool(session_matrix.get(active_tab, False)):
        if perms.role is Role.DEMO:
            role_banner = t(lang, "course.demo_banner")
        elif perms.role in {Role.TEACHER, Role.SUPER_ADMIN}:
            role_banner = t(lang, "course.teacher_banner")

    context = build_course_context(request, course, manifest, perms)
    context.update(
        {
            "session": session,
            "session_badge": session_badge,
            "tabs": tabs,
            "active_tab": active_tab,
            "lesson_doc": lesson_doc,
            "solution_doc": solution_doc,
            "quiz_doc": quiz_doc,
            "quiz_id": session.id,
            "quiz_submit_url": f"/api/c/{course.slug}/quiz/submit",
            "quiz_is_final": False,
            "role_banner": role_banner,
            "prev_session": prev_session,
            "next_session": next_session,
        }
    )
    return render_template(request, "session.html", context)
