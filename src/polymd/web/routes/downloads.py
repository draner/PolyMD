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
from polymd.i18n import t
from polymd.markdown import (
    LabDownload,
    MarkdownError,
    export_standalone_markdown,
    parse_cohort_report,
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
IPYNB_MEDIA_TYPE = "application/x-ipynb+json"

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

    lang = manifest.language
    session = manifest.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.session_not_found"))

    rel_path = session.lesson if content_type == "lesson" else session.solution
    if rel_path is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.document_not_configured"))

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    is_visible = bool(matrix.get(session.id, {}).get(content_type, False))
    if not is_visible and not perms.can_bypass_drip:
        raise HTTPException(status_code=403, detail=t(lang, "errors.content_locked"))

    course_root = state.sync_service.resolve_course_root(course)
    try:
        safe_doc = resolve_safe_path(course_root, rel_path, must_exist=True)
        standalone_md = export_standalone_markdown(safe_doc, course_root)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.document_not_found")) from exc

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
    """Download standalone Markdown or original ``.ipynb`` for a Session's ``solution``."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    lang = manifest.language
    session = manifest.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.session_not_found"))

    sol_nb_path = session.solution_notebook_path()
    if sol_nb_path is not None:
        matrix = ensure_course_drip_defaults(state, course.slug, manifest)
        is_visible = bool(matrix.get(session.id, {}).get("solution", False))
        if not is_visible and not perms.can_bypass_drip:
            raise HTTPException(status_code=403, detail=t(lang, "errors.content_locked"))

        course_root = state.sync_service.resolve_course_root(course)
        try:
            safe_nb = resolve_safe_path(course_root, sol_nb_path, must_exist=True)
        except PathTraversalError as exc:
            raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=t(lang, "errors.notebook_not_found")) from exc

        filename = _sanitize_download_filename(
            f"{course.slug}-{session.id}-solution.ipynb",
            "solution.ipynb",
        )
        return FileResponse(path=safe_nb, media_type=IPYNB_MEDIA_TYPE, filename=filename)

    return _download_session_markdown(request, slug, session_id, "solution")


@router.get("/c/{slug}/download/session/{session_id}/slides.pdf", response_model=None)
async def download_session_slides_pdf(request: Request, slug: str, session_id: str) -> Response:
    """Download the precompiled Marp ``.pdf`` slide deck for a Session."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    lang = manifest.language
    session = manifest.get_session(session_id)
    if session is None or session.slides is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.slides_pdf_not_found"))

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    is_visible = bool(matrix.get(session.id, {}).get("slides", False))
    if not is_visible and not perms.can_bypass_drip:
        raise HTTPException(status_code=403, detail=t(lang, "errors.content_locked"))

    course_root = state.sync_service.resolve_course_root(course)
    try:
        slides_doc = parse_slides(session.slides, course_root)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail=t(lang, "errors.document_parse_error")) from exc

    if not slides_doc.has_pdf or slides_doc.pdf_path is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.slides_pdf_not_found"))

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
    *,
    lang: str,
) -> LabDownload:
    decoded = unquote(raw_ref)
    if decoded.isdigit():
        idx = int(decoded)
        if 0 <= idx < len(downloads):
            return downloads[idx]
        raise HTTPException(status_code=404, detail=t(lang, "errors.lab_download_not_found"))

    try:
        normalized = validate_relative_path(decoded)
    except (PathTraversalError, ValueError) as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc

    for item in downloads:
        item_norm = item.path.strip().replace("\\", "/")
        if item_norm == normalized:
            return item
    raise HTTPException(status_code=404, detail=t(lang, "errors.lab_download_not_found"))


@router.get("/c/{slug}/download/session/{session_id}/lab/notebook", response_model=None)
async def download_session_lab_notebook(
    request: Request,
    slug: str,
    session_id: str,
) -> Response:
    """Download the original ``.ipynb`` file for a Session's notebook ``lab``."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    lang = manifest.language
    session = manifest.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.session_not_found"))

    lab_nb_path = session.lab_notebook_path()
    if lab_nb_path is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.notebook_not_found"))

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    is_visible = bool(matrix.get(session.id, {}).get("lab", False))
    if not is_visible and not perms.can_bypass_drip:
        raise HTTPException(status_code=403, detail=t(lang, "errors.content_locked"))

    course_root = state.sync_service.resolve_course_root(course)
    try:
        safe_nb = resolve_safe_path(course_root, lab_nb_path, must_exist=True)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.notebook_not_found")) from exc

    filename = _sanitize_download_filename(
        f"{course.slug}-{session.id}-lab.ipynb",
        "lab.ipynb",
    )
    return FileResponse(path=safe_nb, media_type=IPYNB_MEDIA_TYPE, filename=filename)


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

    lang = manifest.language
    session = manifest.get_session(session_id)
    if session is None or session.lab is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.lab_download_not_found"))

    lab_md_path = session.lab_markdown_path()
    if lab_md_path is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.lab_download_not_found"))

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    is_visible = bool(matrix.get(session.id, {}).get("lab", False))
    if not is_visible and not perms.can_bypass_drip:
        raise HTTPException(status_code=403, detail=t(lang, "errors.content_locked"))

    course_root = state.sync_service.resolve_course_root(course)
    try:
        safe_lab = resolve_safe_path(course_root, lab_md_path, must_exist=True)
        lab_doc = parse_lab(safe_lab, course_root)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.lab_document_not_found")) from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail=t(lang, "errors.document_parse_error")) from exc

    selected = _resolve_lab_download(lab_doc.downloads, download_ref, lang=lang)
    if selected.resolved_path is None or not selected.exists:
        raise HTTPException(status_code=404, detail=t(lang, "errors.lab_download_not_found"))

    try:
        target = resolve_safe_path(course_root, selected.path, must_exist=True)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.lab_download_not_found")) from exc

    if selected.archive:
        if not target.is_dir():
            raise HTTPException(status_code=404, detail=t(lang, "errors.lab_archive_not_found"))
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
        raise HTTPException(status_code=404, detail=t(lang, "errors.lab_file_not_found"))

    guessed_type, _ = mimetypes.guess_type(target.name)
    filename = _sanitize_download_filename(target.name, f"{course.slug}-{session.id}-lab-file")
    return FileResponse(
        path=target,
        media_type=guessed_type or "application/octet-stream",
        filename=filename,
    )


@router.get("/c/{slug}/download/page/{page_id}", response_model=None)
async def download_resource_page(request: Request, slug: str, page_id: str) -> Response:
    """Download standalone Base64-embedded Markdown for a Resource ``page``."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    lang = manifest.language
    if manifest.resources is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.resource_page_not_found"))

    page_cfg = next((p for p in manifest.resources.pages if p.id == page_id), None)
    if page_cfg is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.resource_page_not_found"))

    course_root = state.sync_service.resolve_course_root(course)
    try:
        safe_doc = resolve_safe_path(course_root, page_cfg.file, must_exist=True)
        standalone_md = export_standalone_markdown(safe_doc, course_root)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.document_not_found")) from exc

    filename = _sanitize_download_filename(
        f"{course.slug}-page-{page_cfg.id}.md",
        f"{course.slug}-page.md",
    )
    return Response(
        content=standalone_md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/c/{slug}/download/collection/{collection_id}/{item_path:path}", response_model=None)
async def download_collection_item(
    request: Request,
    slug: str,
    collection_id: str,
    item_path: str,
) -> Response:
    """Download standalone Base64-embedded Markdown for a Collection item."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    lang = manifest.language
    if manifest.resources is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.collection_item_not_found"))

    coll_cfg = next(
        (c for c in manifest.resources.collections if c.id == collection_id),
        None,
    )
    if coll_cfg is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.collection_not_found"))

    decoded_item = unquote(item_path)
    try:
        validated_item = validate_relative_path(decoded_item)
    except (PathTraversalError, ValueError) as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc

    course_root = state.sync_service.resolve_course_root(course)
    try:
        safe_coll_dir = resolve_safe_path(course_root, coll_cfg.dir, must_exist=True)
        safe_item = resolve_safe_path(safe_coll_dir, validated_item, must_exist=True)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=404, detail=t(lang, "errors.collection_item_not_found")
        ) from exc

    resolved_root = course_root.resolve()
    resolved_coll = safe_coll_dir.resolve()
    if (
        not safe_item.is_relative_to(resolved_root)
        or not safe_item.is_relative_to(resolved_coll)
        or not safe_item.is_file()
        or safe_item.suffix.lower() != ".md"
        or safe_item.name.lower() == "readme.md"
    ):
        raise HTTPException(status_code=404, detail=t(lang, "errors.collection_item_not_found"))

    try:
        standalone_md = export_standalone_markdown(safe_item, course_root)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc

    filename = _sanitize_download_filename(safe_item.name, f"{course.slug}-{collection_id}.md")
    return Response(
        content=standalone_md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/c/{slug}/download/report/{report_id}", response_model=None)
async def download_cohort_report(
    request: Request,
    slug: str,
    report_id: str,
) -> Response:
    """Download sanitized Markdown for a Cohort Report entry."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    lang = manifest.language
    if manifest.assessments is None or manifest.assessments.reports is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.report_not_found"))

    decoded_id = unquote(report_id)
    try:
        validate_relative_path(decoded_id)
    except (PathTraversalError, ValueError) as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc

    course_root = state.sync_service.resolve_course_root(course)
    try:
        safe_dir = resolve_safe_path(
            course_root, manifest.assessments.reports.dir, must_exist=True
        )
        cohort_doc = parse_cohort_report(safe_dir, course_root)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.report_not_found")) from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail=t(lang, "errors.document_parse_error")) from exc

    target_report = next(
        (report for report in cohort_doc.reports if report.id == decoded_id),
        None,
    )
    if target_report is None:
        raise HTTPException(status_code=404, detail=t(lang, "errors.report_not_found"))

    filename = _sanitize_download_filename(
        target_report.filename,
        f"{course.slug}-report-{target_report.id}.md",
    )
    return Response(
        content=target_report.sanitized_markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/c/{slug}/download/{raw_path:path}", response_model=None)
async def download_traversal_guard(request: Request, slug: str, raw_path: str) -> Response:
    """Reject unmatched or traversal download paths cleanly without exposing host files."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    lang = manifest.language
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    decoded = unquote(raw_path)
    try:
        validate_relative_path(decoded)
    except (PathTraversalError, ValueError) as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    raise HTTPException(status_code=404, detail=t(lang, "errors.download_not_found"))
