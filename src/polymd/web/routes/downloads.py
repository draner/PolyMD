"""Controlled download routes enforcing Access Mode, Drip Content, and path confinement."""

from __future__ import annotations

from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from polymd.config import PathTraversalError, resolve_safe_path, validate_relative_path
from polymd.markdown import export_standalone_markdown
from polymd.web.deps import (
    build_course_login_redirect,
    ensure_course_drip_defaults,
    get_course_permissions,
    get_state,
    require_course_and_manifest,
)

router = APIRouter()


def _download_session_markdown(
    request: Request,
    slug: str,
    session_id: str,
    content_type: str,
) -> Response:
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    session = manifest.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    rel_path = session.lesson if content_type == "lesson" else session.solution
    if rel_path is None:
        raise HTTPException(status_code=404, detail="Requested document is not configured")

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    is_visible = bool(matrix.get(session.id, {}).get(content_type, False))
    if not is_visible and not perms.can_bypass_drip:
        raise HTTPException(status_code=403, detail="This content is currently locked")

    course_root = state.sync_service.resolve_course_root(course)
    try:
        safe_doc = resolve_safe_path(course_root, rel_path, must_exist=True)
        standalone_md = export_standalone_markdown(safe_doc, course_root)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail="Access denied") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Document not found") from exc

    filename = f"{course.slug}-{session.id}-{content_type}.md"
    return Response(
        content=standalone_md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/c/{slug}/download/session/{session_id}/lesson", response_model=None)
async def download_session_lesson(request: Request, slug: str, session_id: str) -> Response:
    """Download standalone Base64-embedded Markdown for a Session's ``lesson``."""
    return _download_session_markdown(request, slug, session_id, "lesson")


@router.get("/c/{slug}/download/session/{session_id}/solution", response_model=None)
async def download_session_solution(request: Request, slug: str, session_id: str) -> Response:
    """Download standalone Base64-embedded Markdown for a Session's ``solution``."""
    return _download_session_markdown(request, slug, session_id, "solution")


@router.get("/c/{slug}/download/{raw_path:path}", response_model=None)
async def download_traversal_guard(request: Request, slug: str, raw_path: str) -> Response:
    """Reject unmatched or traversal download paths cleanly without exposing host files."""
    state = get_state(request)
    course, _manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    decoded = unquote(raw_path)
    try:
        validate_relative_path(decoded)
    except (PathTraversalError, ValueError) as exc:
        raise HTTPException(status_code=403, detail="Access denied") from exc
    raise HTTPException(status_code=404, detail="Download not found")
