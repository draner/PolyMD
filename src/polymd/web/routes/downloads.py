"""Controlled download routes enforcing Access Mode, Drip Content, and path confinement."""

from __future__ import annotations

import io
import mimetypes
import os
import zipfile
from pathlib import Path
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

from polymd.config import PathTraversalError, resolve_safe_path, validate_relative_path
from polymd.markdown import (
    LabDownload,
    MarkdownError,
    export_standalone_markdown,
    parse_lab,
    parse_slides,
)
from polymd.web.deps import (
    build_course_login_redirect,
    ensure_course_drip_defaults,
    get_course_permissions,
    get_state,
    require_course_and_manifest,
)

EXCLUDED_ARCHIVE_DIRS = frozenset({".venv", ".git", "__pycache__"})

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


@router.get("/c/{slug}/download/session/{session_id}/slides.pdf", response_model=None)
async def download_session_slides_pdf(request: Request, slug: str, session_id: str) -> Response:
    """Download the precompiled Marp ``.pdf`` slide deck for a Session."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    session = manifest.get_session(session_id)
    if session is None or session.slides is None:
        raise HTTPException(status_code=404, detail="Slides PDF not found")

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    is_visible = bool(matrix.get(session.id, {}).get("slides", False))
    if not is_visible and not perms.can_bypass_drip:
        raise HTTPException(status_code=403, detail="This content is currently locked")

    course_root = state.sync_service.resolve_course_root(course)
    try:
        slides_doc = parse_slides(session.slides, course_root)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail="Access denied") from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail="Document parsing error") from exc

    if not slides_doc.has_pdf or slides_doc.pdf_path is None:
        raise HTTPException(status_code=404, detail="Slides PDF not found")

    filename = f"{course.slug}-{session.id}-slides.pdf"
    return FileResponse(
        path=slides_doc.pdf_path,
        media_type="application/pdf",
        filename=filename,
    )


def _sanitize_download_filename(name: str, fallback: str) -> str:
    cleaned = name.replace('"', "").replace("\r", "").replace("\n", "").strip()
    return cleaned or fallback


def _build_zip_archive(directory: Path) -> bytes:
    """Build an in-memory ZIP archive excluding internal dirs and escaping symlinks."""
    root = directory.resolve()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for current_root, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(
                d for d in dirnames if d not in EXCLUDED_ARCHIVE_DIRS
            )
            current_path = Path(current_root)
            for filename in sorted(filenames):
                entry = current_path / filename
                if entry.is_symlink():
                    try:
                        resolved_entry = entry.resolve(strict=True)
                    except OSError:
                        continue
                    if not resolved_entry.is_relative_to(root):
                        continue
                    source_file = resolved_entry
                else:
                    source_file = entry
                if not source_file.is_file():
                    continue
                arcname = entry.relative_to(root).as_posix()
                zf.write(source_file, arcname=arcname)
    return buffer.getvalue()


def _resolve_lab_download(
    downloads: tuple[LabDownload, ...],
    raw_ref: str,
) -> LabDownload:
    decoded = unquote(raw_ref)
    if decoded.isdigit():
        idx = int(decoded)
        if 0 <= idx < len(downloads):
            return downloads[idx]
        raise HTTPException(status_code=404, detail="Lab download not found")

    try:
        normalized = validate_relative_path(decoded)
    except (PathTraversalError, ValueError) as exc:
        raise HTTPException(status_code=403, detail="Access denied") from exc

    for item in downloads:
        item_norm = item.path.strip().replace("\\", "/")
        if item_norm == normalized:
            return item
    raise HTTPException(status_code=404, detail="Lab download not found")


@router.get("/c/{slug}/download/session/{session_id}/lab/{download_ref:path}", response_model=None)
async def download_session_lab_artifact(
    request: Request,
    slug: str,
    session_id: str,
    download_ref: str,
) -> Response:
    """Download a declared lab file (``archive: false``) or directory ZIP (``archive: true``)."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    session = manifest.get_session(session_id)
    if session is None or session.lab is None:
        raise HTTPException(status_code=404, detail="Lab download not found")

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    is_visible = bool(matrix.get(session.id, {}).get("lab", False))
    if not is_visible and not perms.can_bypass_drip:
        raise HTTPException(status_code=403, detail="This content is currently locked")

    course_root = state.sync_service.resolve_course_root(course)
    try:
        safe_lab = resolve_safe_path(course_root, session.lab, must_exist=True)
        lab_doc = parse_lab(safe_lab, course_root)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail="Access denied") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Lab document not found") from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail="Document parsing error") from exc

    selected = _resolve_lab_download(lab_doc.downloads, download_ref)
    if selected.resolved_path is None or not selected.exists:
        raise HTTPException(status_code=404, detail="Lab download not found")

    try:
        target = resolve_safe_path(course_root, selected.path, must_exist=True)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail="Access denied") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Lab download not found") from exc

    if selected.archive:
        if not target.is_dir():
            raise HTTPException(status_code=404, detail="Lab archive directory not found")
        payload = _build_zip_archive(target)
        archive_name = _sanitize_download_filename(
            f"{target.name}.zip",
            f"{course.slug}-{session.id}-lab.zip",
        )
        return Response(
            content=payload,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{archive_name}"'},
        )

    if not target.is_file():
        raise HTTPException(status_code=404, detail="Lab file not found")

    guessed_type, _ = mimetypes.guess_type(target.name)
    filename = _sanitize_download_filename(target.name, f"{course.slug}-{session.id}-lab-file")
    return FileResponse(
        path=target,
        media_type=guessed_type or "application/octet-stream",
        filename=filename,
    )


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
