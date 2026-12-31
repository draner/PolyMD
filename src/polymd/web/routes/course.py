"""Course-scoped HTML routes: login, course home, and unified session view."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from pathlib import Path
from typing import Literal
from urllib.parse import quote, unquote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from polymd.auth import (
    Role,
    course_cookie_name,
    create_session_token,
    is_safe_redirect_url,
    resolve_cookie_attributes,
    verify_course_password,
)
from polymd.config import (
    CourseEntry,
    CourseManifest,
    PathTraversalError,
    resolve_safe_path,
    validate_relative_path,
)
from polymd.i18n import t
from polymd.markdown import (
    LabDocument,
    LessonDocument,
    MarkdownError,
    NotebookDocument,
    QuizDocument,
    SlidesDocument,
    SolutionDocument,
    detect_rich_assets,
    parse_lab,
    parse_lesson,
    parse_notebook,
    parse_quiz,
    parse_slides,
    parse_solution,
)
from polymd.web.deps import (
    CoursePermissions,
    build_course_context,
    build_course_login_redirect,
    build_notebook_config_payload,
    build_notebook_mounted_files,
    build_render_labels,
    build_session_drip_specs,
    ensure_course_drip_defaults,
    get_client_ip,
    get_course_permissions,
    get_state,
    guess_asset_media_type,
    render_template,
    require_course_and_manifest,
    resolve_notebook_runtime_urls,
    resolve_theme,
    rewrite_relative_image_urls,
    serialize_notebook_config_json,
    serve_confined_asset,
)

router = APIRouter()

_BASE_TAG_RE = re.compile(r"<base\b", re.IGNORECASE)
_HEAD_OPEN_RE = re.compile(r"<head\b[^>]*>", re.IGNORECASE)
_HEAD_CLOSE_RE = re.compile(r"</head\s*>", re.IGNORECASE)
_HTML_OPEN_RE = re.compile(r"<html\b[^>]*>", re.IGNORECASE)

_SLIDE_EMBED_TAGS: dict[str, str] = {
    "preview": (
        '<style data-polymd-slide-embed="preview">'
        '.bespoke-marp-osc button[data-bespoke-marp-osc="fullscreen"], '
        '.bespoke-marp-osc button[data-bespoke-marp-osc="presenter"] '
        "{ display: none !important; }"
        "</style>"
        '<script src="/static/js/slide-embed-guard.js"></script>'
    ),
    "presenter": (
        '<style data-polymd-slide-embed="presenter">'
        ".bespoke-marp-osc { display: none !important; }"
        "</style>"
    ),
}


class _MarpNoteStripper(HTMLParser):
    """Strip ``<div class="bespoke-marp-note">...</div>`` elements preserving all other markup."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._parts: list[str] = []
        self._skip_depth = 0

    @staticmethod
    def _is_note_div(tag: str, attrs: list[tuple[str, str | None]]) -> bool:
        if tag.lower() != "div":
            return False
        for name, value in attrs:
            if name.lower() == "class" and value and "bespoke-marp-note" in value.split():
                return True
        return False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skip_depth > 0:
            if tag.lower() == "div":
                self._skip_depth += 1
            return
        if self._is_note_div(tag, attrs):
            self._skip_depth = 1
            return
        raw = self.get_starttag_text()
        if raw is not None:
            self._parts.append(raw)

    def handle_endtag(self, tag: str) -> None:
        if self._skip_depth > 0:
            if tag.lower() == "div":
                self._skip_depth -= 1
            return
        self._parts.append(f"</{tag}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skip_depth > 0 or self._is_note_div(tag, attrs):
            return
        raw = self.get_starttag_text()
        if raw is not None:
            self._parts.append(raw)

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"&#{name};")

    def handle_comment(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"<!--{data}-->")

    def handle_decl(self, decl: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"<!{decl}>")

    def handle_pi(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"<?{data}>")

    def get_html(self) -> str:
        return "".join(self._parts)


def _strip_marp_notes(html_content: str) -> str:
    """Remove Marp speaker-note ``<div>`` elements so private cues never leak to students."""
    stripper = _MarpNoteStripper()
    stripper.feed(html_content)
    stripper.close()
    return stripper.get_html()


def _inject_slide_embed_style(
    html_content: str,
    embed: Literal["preview", "presenter"] | None,
) -> str:
    """Inject targeted CSS (and external embed guard script for ``preview``) into slide HTML."""
    if embed is None:
        return html_content
    embed_tags = _SLIDE_EMBED_TAGS[embed]
    head_close = _HEAD_CLOSE_RE.search(html_content)
    if head_close is not None:
        idx = head_close.start()
        return f"{html_content[:idx]}{embed_tags}{html_content[idx:]}"
    head_open = _HEAD_OPEN_RE.search(html_content)
    if head_open is not None:
        idx = head_open.end()
        return f"{html_content[:idx]}{embed_tags}{html_content[idx:]}"
    return f"{embed_tags}{html_content}"


def _inject_base_href(html_content: str, base_href: str) -> str:
    """Inject a ``<base href="...">`` tag into slide HTML without duplicating existing ones."""
    if _BASE_TAG_RE.search(html_content):
        return html_content
    base_tag = f'<base href="{html.escape(base_href, quote=True)}">'
    head_match = _HEAD_OPEN_RE.search(html_content)
    if head_match is not None:
        idx = head_match.end()
        return f"{html_content[:idx]}{base_tag}{html_content[idx:]}"
    html_match = _HTML_OPEN_RE.search(html_content)
    if html_match is not None:
        idx = html_match.end()
        return f"{html_content[:idx]}<head>{base_tag}</head>{html_content[idx:]}"
    return f"<head>{base_tag}</head>{html_content}"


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
class PrimaryCtaView:
    """Single Resume/Start call-to-action displayed in the Course Home header."""

    session_id: str
    badge: str
    title: str
    is_resume: bool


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
    state = get_state(request)
    perms = get_course_permissions(request, course)
    resolved_theme = resolve_theme(
        state.config.platform.theme,
        manifest.theme,
        course_slug=course.slug,
        can_view_course_branding=perms.can_view_course,
    )
    response = render_template(
        request,
        "login.html",
        {
            "lang": lang,
            "course_slug": course.slug,
            "course_title": manifest.title,
            "course_accent": manifest.theme.accent,
            "theme": resolved_theme,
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

    primary_cta: PrimaryCtaView | None = None
    latest_open_idx = -1
    for idx, card in enumerate(session_cards):
        if any(item.is_visible for item in card.items):
            latest_open_idx = idx
    if latest_open_idx >= 0:
        target = session_cards[latest_open_idx]
        primary_cta = PrimaryCtaView(
            session_id=target.id,
            badge=target.badge,
            title=target.title,
            is_resume=latest_open_idx > 0,
        )
    elif session_cards and perms.can_bypass_drip:
        target = session_cards[0]
        primary_cta = PrimaryCtaView(
            session_id=target.id,
            badge=target.badge,
            title=target.title,
            is_resume=False,
        )

    role_banner: str | None = None
    if perms.role is Role.DEMO:
        role_banner = t(lang, "course.demo_banner")
    elif perms.role in {Role.TEACHER, Role.SUPER_ADMIN}:
        role_banner = t(lang, "course.teacher_banner")

    context = build_course_context(request, course, manifest, perms, drip_matrix=matrix)
    context.update(
        {
            "drip_summary": summary,
            "session_cards": session_cards,
            "primary_cta": primary_cta,
            "role_banner": role_banner,
        }
    )
    return render_template(request, "course_home.html", context)


def _load_notebook_doc(
    course_root_path: Path,
    rel_path: str,
    *,
    course_slug: str,
    lang: str,
) -> NotebookDocument:
    safe_path = resolve_safe_path(course_root_path, rel_path, must_exist=True)
    labels = build_render_labels(lang)
    doc = parse_notebook(safe_path, course_root_path, render_labels=labels)
    rewritten_cells = tuple(
        replace(
            cell,
            rendered_html=rewrite_relative_image_urls(
                cell.rendered_html,
                course_slug=course_slug,
                doc_path=safe_path,
                course_root=course_root_path,
            ),
        )
        if cell.cell_type == "markdown"
        else cell
        for cell in doc.cells
    )
    return replace(doc, cells=rewritten_cells)


def _load_markdown_doc(
    course_root_path: Path,
    rel_path: str,
    *,
    kind: str,
    course_slug: str,
    lang: str,
) -> LessonDocument | SolutionDocument | LabDocument:
    safe_path = resolve_safe_path(course_root_path, rel_path, must_exist=True)
    labels = build_render_labels(lang)
    doc: LessonDocument | SolutionDocument | LabDocument
    if kind == "solution":
        doc = parse_solution(safe_path, course_root_path, render_labels=labels)
    elif kind == "lab":
        doc = parse_lab(safe_path, course_root_path, render_labels=labels)
    else:
        doc = parse_lesson(safe_path, course_root_path, render_labels=labels)
    rewritten_html = rewrite_relative_image_urls(
        doc.html,
        course_slug=course_slug,
        doc_path=safe_path,
        course_root=course_root_path,
    )
    return replace(doc, html=rewritten_html)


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
        raise HTTPException(status_code=404, detail=t(manifest.language, "errors.session_not_found"))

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

    session_matrix = matrix.get(session.id, {})
    active_tab: str | None = None
    if configured:
        default_tab = manifest.layout.default_tab
        if tab is not None and tab in configured:
            active_tab = tab
        elif (
            default_tab is not None
            and default_tab in configured
            and (bool(session_matrix.get(default_tab, False)) or perms.can_bypass_drip)
        ):
            active_tab = default_tab
        else:
            active_tab = configured[0]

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
    solution_notebook_doc: NotebookDocument | None = None
    solution_notebook_config_json: str | None = None
    solution_notebook_packages: tuple[str, ...] = ()
    slides_doc: SlidesDocument | None = None
    lab_doc: LabDocument | None = None
    lab_notebook_doc: NotebookDocument | None = None
    lab_notebook_config_json: str | None = None
    lab_notebook_packages: tuple[str, ...] = ()
    quiz_doc: QuizDocument | None = None
    course_root = state.sync_service.resolve_course_root(course)
    runtime_cfg = state.config.platform.python_runtime
    runtime_base_url, worker_url = resolve_notebook_runtime_urls(runtime_cfg)

    def _is_unlocked(ct: str) -> bool:
        return bool(session_matrix.get(ct, False)) or perms.can_bypass_drip

    try:
        if active_tab == "lesson" and session.lesson is not None and _is_unlocked("lesson"):
            parsed = _load_markdown_doc(
                course_root, session.lesson, kind="lesson", course_slug=course.slug, lang=lang
            )
            assert isinstance(parsed, LessonDocument)
            lesson_doc = parsed
        elif (
            active_tab == "solution"
            and session.solution is not None
            and _is_unlocked("solution")
        ):
            sol_nb_path = session.solution_notebook_path()
            if sol_nb_path is not None:
                solution_notebook_doc = _load_notebook_doc(
                    course_root, sol_nb_path, course_slug=course.slug, lang=lang
                )
                solution_notebook_packages = manifest.merged_lab_packages(session)
                sol_payload = build_notebook_config_payload(
                    notebook_doc=solution_notebook_doc,
                    mode=runtime_cfg.mode,
                    allow_pypi=runtime_cfg.allow_pypi,
                    packages=solution_notebook_packages,
                    course_slug=course.slug,
                    session_id=session.id,
                    role="solution",
                    download_original_url=f"/c/{course.slug}/download/session/{session.id}/solution",
                    export_filename=f"{course.slug}-{session.id}-solution.ipynb",
                    lang=lang,
                    runtime_base_url=runtime_base_url,
                    worker_url=worker_url,
                    files=build_notebook_mounted_files(
                        course.slug,
                        session.id,
                        "solution",
                        session.lab_files(),
                    ),
                )
                solution_notebook_config_json = serialize_notebook_config_json(sol_payload)
            else:
                sol_md_path = session.solution_markdown_path()
                assert sol_md_path is not None
                parsed = _load_markdown_doc(
                    course_root, sol_md_path, kind="solution", course_slug=course.slug, lang=lang
                )
                assert isinstance(parsed, SolutionDocument)
                solution_doc = parsed
        elif active_tab == "slides" and session.slides is not None and _is_unlocked("slides"):
            slides_doc = parse_slides(session.slides, course_root)
        elif active_tab == "lab" and session.lab is not None and _is_unlocked("lab"):
            lab_md_path = session.lab_markdown_path()
            if lab_md_path is not None:
                parsed = _load_markdown_doc(
                    course_root, lab_md_path, kind="lab", course_slug=course.slug, lang=lang
                )
                assert isinstance(parsed, LabDocument)
                lab_doc = parsed
            lab_nb_path = session.lab_notebook_path()
            if lab_nb_path is not None:
                lab_notebook_doc = _load_notebook_doc(
                    course_root, lab_nb_path, course_slug=course.slug, lang=lang
                )
                lab_notebook_packages = manifest.merged_lab_packages(session)
                lab_payload = build_notebook_config_payload(
                    notebook_doc=lab_notebook_doc,
                    mode=runtime_cfg.mode,
                    allow_pypi=runtime_cfg.allow_pypi,
                    packages=lab_notebook_packages,
                    course_slug=course.slug,
                    session_id=session.id,
                    role="lab",
                    download_original_url=f"/c/{course.slug}/download/session/{session.id}/lab/notebook",
                    export_filename=f"{course.slug}-{session.id}-lab.ipynb",
                    lang=lang,
                    runtime_base_url=runtime_base_url,
                    worker_url=worker_url,
                    files=build_notebook_mounted_files(
                        course.slug,
                        session.id,
                        "lab",
                        session.lab_files(),
                    ),
                )
                lab_notebook_config_json = serialize_notebook_config_json(lab_payload)
        elif active_tab == "quiz" and session.quiz is not None and _is_unlocked("quiz"):
            safe_quiz_path = resolve_safe_path(course_root, session.quiz, must_exist=True)
            quiz_doc = parse_quiz(safe_quiz_path, course_root=course_root, strict=False)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.document_not_found")) from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail=t(lang, "errors.document_parse_error")) from exc

    role_banner: str | None = None
    if active_tab is not None and not bool(session_matrix.get(active_tab, False)):
        if perms.role is Role.DEMO:
            role_banner = t(lang, "course.demo_banner")
        elif perms.role in {Role.TEACHER, Role.SUPER_ADMIN}:
            role_banner = t(lang, "course.teacher_banner")

    context = build_course_context(request, course, manifest, perms, drip_matrix=matrix)
    context.update(
        {
            "session": session,
            "session_badge": session_badge,
            "tabs": tabs,
            "active_tab": active_tab,
            "lesson_doc": lesson_doc,
            "solution_doc": solution_doc,
            "solution_notebook_doc": solution_notebook_doc,
            "solution_notebook_config_json": solution_notebook_config_json,
            "solution_notebook_packages": solution_notebook_packages,
            "slides_doc": slides_doc,
            "lab_doc": lab_doc,
            "lab_notebook_doc": lab_notebook_doc,
            "lab_notebook_config_json": lab_notebook_config_json,
            "lab_notebook_packages": lab_notebook_packages,
            "notebook_mode": runtime_cfg.mode,
            "quiz_doc": quiz_doc,
            "quiz_id": session.id,
            "quiz_submit_url": f"/api/c/{course.slug}/quiz/submit",
            "quiz_is_final": False,
            "role_banner": role_banner,
            "prev_session": prev_session,
            "next_session": next_session,
        }
    )
    html_fragments: list[str | None] = [
        lesson_doc.html if lesson_doc is not None else None,
        solution_doc.html if solution_doc is not None else None,
        lab_doc.html if lab_doc is not None else None,
        lab_notebook_doc.markdown_html if lab_notebook_doc is not None else None,
        solution_notebook_doc.markdown_html if solution_notebook_doc is not None else None,
    ]
    if quiz_doc is not None:
        for question in quiz_doc.questions:
            html_fragments.append(question.prompt)
            html_fragments.extend(opt.text for opt in question.options)
    needs_mermaid, needs_katex = detect_rich_assets(*html_fragments)
    needs_notebook = lab_notebook_doc is not None or solution_notebook_doc is not None

    return render_template(
        request,
        "session.html",
        context,
        needs_mermaid=needs_mermaid,
        needs_katex=needs_katex,
        needs_notebook=needs_notebook,
    )


@dataclass(frozen=True)
class _SlidesAccess:
    """Validated slides request context shared by viewer, presenter, raw, and asset routes."""

    course: CourseEntry
    manifest: CourseManifest
    perms: CoursePermissions
    session_id: str
    session_index: int
    slides_doc: SlidesDocument
    is_visible: bool


def _require_slides_access(
    request: Request,
    slug: str,
    session_id: str,
    *,
    require_manager: bool = False,
) -> _SlidesAccess | RedirectResponse:
    """Validate Access Mode, optional manager Role, Session slides config, Drip, and deck parse."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    lang = manifest.language
    if require_manager and not perms.can_manage_course:
        raise HTTPException(status_code=403, detail=t(lang, "errors.presenter_forbidden"))

    session = manifest.get_session(session_id)
    if session is None or session.slides is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.slides_not_found"))

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    is_visible = bool(matrix.get(session.id, {}).get("slides", False))
    if not require_manager and not is_visible and not perms.can_bypass_drip:
        raise HTTPException(status_code=403, detail=t(lang, "errors.content_locked"))

    session_index = 1
    for idx, candidate in enumerate(manifest.sessions, start=1):
        if candidate.id == session.id:
            session_index = idx
            break

    course_root = state.sync_service.resolve_course_root(course)
    try:
        slides_doc = parse_slides(session.slides, course_root)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail=t(lang, "errors.document_parse_error")) from exc

    return _SlidesAccess(
        course=course,
        manifest=manifest,
        perms=perms,
        session_id=session.id,
        session_index=session_index,
        slides_doc=slides_doc,
        is_visible=is_visible,
    )


def _build_presenter_context(
    request: Request,
    slug: str,
    session_id: str,
) -> dict[str, object] | RedirectResponse:
    """Enforce Access Mode and ``can_manage_course`` and build shared Slide Presenter context."""
    access = _require_slides_access(request, slug, session_id, require_manager=True)
    if isinstance(access, RedirectResponse):
        return access

    lang = access.manifest.language
    session = access.manifest.get_session(access.session_id)
    assert session is not None
    is_drip_locked = not access.is_visible
    role_banner = t(lang, "slides.drip_locked_note") if is_drip_locked else None

    context = build_course_context(request, access.course, access.manifest, access.perms)
    context.update(
        {
            "session": session,
            "session_badge": session.label or t(lang, "session.badge", index=access.session_index),
            "slides_doc": access.slides_doc,
            "is_drip_locked": is_drip_locked,
            "role_banner": role_banner,
        }
    )
    return context


@router.get("/c/{slug}/slides/{session_id}", response_model=None)
async def slides_viewer(request: Request, slug: str, session_id: str) -> Response:
    """Render the standalone teacher-only Slide Presenter stage for a Session."""
    context = _build_presenter_context(request, slug, session_id)
    if isinstance(context, RedirectResponse):
        return context
    return render_template(request, "slides_viewer.html", context)


@router.get("/c/{slug}/slides/{session_id}/presenter", response_model=None)
async def slides_presenter_window(request: Request, slug: str, session_id: str) -> Response:
    """Render the standalone teacher-only Dual-screen Presenter Window for a Session."""
    context = _build_presenter_context(request, slug, session_id)
    if isinstance(context, RedirectResponse):
        return context
    return render_template(request, "slides_presenter.html", context)


@router.get("/c/{slug}/slides/{session_id}/raw", response_model=None)
async def slides_raw_html(
    request: Request,
    slug: str,
    session_id: str,
    embed: Literal["preview", "presenter"] | None = None,
) -> Response:
    """Serve the precompiled Marp ``.html`` deck directly for iframe embedding."""
    access = _require_slides_access(request, slug, session_id)
    if isinstance(access, RedirectResponse):
        return access

    can_manage = access.perms.can_manage_course
    view_mode = (request.query_params.get("view") or "").strip().lower()
    if view_mode == "presenter" and not can_manage:
        raise HTTPException(
            status_code=403, detail=t(access.manifest.language, "errors.presenter_forbidden")
        )

    slides_doc = access.slides_doc
    if not slides_doc.has_html or slides_doc.html_path is None:
        raise HTTPException(
            status_code=404, detail=t(access.manifest.language, "errors.slides_html_not_found")
        )

    html_content = slides_doc.html_path.read_text(encoding="utf-8")
    if not can_manage:
        html_content = _strip_marp_notes(html_content)
    base_href = f"/c/{quote(slug, safe='')}/slides/{quote(session_id, safe='')}/assets/"
    rendered = _inject_base_href(html_content, base_href)
    rendered = _inject_slide_embed_style(rendered, embed)
    return HTMLResponse(content=rendered)


def _serve_course_theme_asset(request: Request, slug: str, attr: str) -> Response:
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)
    course_root = state.sync_service.resolve_course_root(course)
    rel_path: str | None = getattr(manifest.theme, attr)
    return serve_confined_asset(course_root, rel_path, lang=manifest.language)


@router.get("/c/{slug}/theme/logo", response_model=None)
async def course_theme_logo(request: Request, slug: str) -> Response:
    """Serve the course's optional logo asset enforcing Course Access Mode."""
    return _serve_course_theme_asset(request, slug, "logo")


@router.get("/c/{slug}/theme/favicon", response_model=None)
async def course_theme_favicon(request: Request, slug: str) -> Response:
    """Serve the course's optional favicon asset enforcing Course Access Mode."""
    return _serve_course_theme_asset(request, slug, "favicon")


@router.get(
    "/c/{slug}/session/{session_id}/notebook/{role}/files/{file_path:path}",
    response_model=None,
)
async def notebook_mounted_file(
    request: Request,
    slug: str,
    session_id: str,
    role: str,
    file_path: str,
) -> Response:
    """Serve an explicitly declared mounted ``files[]`` entry for an active Python Notebook."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    lang = manifest.language
    if role not in {"lab", "solution"}:
        raise HTTPException(status_code=404, detail=t(lang, "errors.notebook_not_found"))

    session = manifest.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.session_not_found"))

    if role == "lab":
        notebook_path = session.lab_notebook_path()
        declared_files = session.lab_files()
    else:
        notebook_path = session.solution_notebook_path()
        declared_files = session.lab_files()

    if notebook_path is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.notebook_not_found"))

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    is_visible = bool(matrix.get(session.id, {}).get(role, False))
    if not is_visible and not perms.can_bypass_drip:
        raise HTTPException(status_code=403, detail=t(lang, "errors.content_locked"))

    decoded = unquote(file_path)
    try:
        safe_rel = validate_relative_path(decoded)
    except (PathTraversalError, ValueError) as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc

    normalized_declared = {validate_relative_path(item) for item in declared_files}
    if safe_rel not in normalized_declared:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403"))

    course_root = state.sync_service.resolve_course_root(course).resolve()
    return serve_confined_asset(course_root, safe_rel, lang=lang)


@router.get("/c/{slug}/assets/{asset_path:path}", response_model=None)
async def course_asset(
    request: Request,
    slug: str,
    asset_path: str,
) -> Response:
    """Serve course-confined static assets referenced by rendered Markdown documents."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    course_root = state.sync_service.resolve_course_root(course).resolve()
    decoded = unquote(asset_path)
    return serve_confined_asset(course_root, decoded, lang=manifest.language)


@router.get("/c/{slug}/slides/{session_id}/assets/{asset_path:path}", response_model=None)
async def slides_asset(
    request: Request,
    slug: str,
    session_id: str,
    asset_path: str,
) -> Response:
    """Serve relative slide images/assets strictly confined to ``slides_dir`` and ``course_root``."""
    access = _require_slides_access(request, slug, session_id)
    if isinstance(access, RedirectResponse):
        return access
    course = access.course
    manifest = access.manifest
    slides_doc = access.slides_doc
    lang = manifest.language
    state = get_state(request)
    course_root = state.sync_service.resolve_course_root(course).resolve()

    if slides_doc.html_path is not None:
        slides_dir = slides_doc.html_path.parent
    elif slides_doc.source_path is not None:
        slides_dir = slides_doc.source_path.parent
    else:
        slides_dir = course_root

    decoded = unquote(asset_path)
    try:
        safe_rel = validate_relative_path(decoded)
        target = resolve_safe_path(slides_dir, safe_rel)
    except (PathTraversalError, ValueError) as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc

    if not target.is_relative_to(course_root):
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403"))
    if not target.is_file():
        raise HTTPException(status_code=404, detail=t(lang, "errors.slide_asset_not_found"))

    return FileResponse(path=target, media_type=guess_asset_media_type(target))
