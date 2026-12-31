"""Drip-aware Course Search API (``GET /api/c/{slug}/search``)."""

from __future__ import annotations

import re
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from polymd.config import PathTraversalError, resolve_safe_path
from polymd.i18n import t
from polymd.markdown import (
    MarkdownError,
    RenderLabels,
    parse_collection,
    parse_lab,
    parse_lesson,
    parse_notebook,
    parse_page,
    parse_quiz,
    parse_slides,
    parse_solution,
    search_collection,
)
from polymd.web.deps import (
    build_render_labels,
    ensure_course_drip_defaults,
    get_course_permissions,
    get_state,
    require_course_and_manifest,
)

router = APIRouter()

MIN_QUERY_LENGTH = 2
MAX_ITEMS_PER_GROUP = 15
MAX_TOTAL_ITEMS = 30
EXCERPT_WINDOW_CHARS = 140

_WHITESPACE_RE = re.compile(r"\s+")
_BLOCK_TAGS = frozenset(
    {
        "p",
        "div",
        "br",
        "li",
        "ul",
        "ol",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "tr",
        "td",
        "th",
        "pre",
        "blockquote",
        "section",
        "article",
        "header",
        "footer",
        "hr",
    }
)


class _PlainTextExtractor(HTMLParser):
    """Strip HTML tags into normalized plain text without leaking markup."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        if lower in {"script", "style"}:
            self._skip_depth += 1
            return
        if self._skip_depth == 0 and lower in _BLOCK_TAGS:
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in {"script", "style"} and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth == 0 and lower in _BLOCK_TAGS:
            self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def get_text(self) -> str:
        return _WHITESPACE_RE.sub(" ", "".join(self._parts)).strip()


def _html_to_plain_text(raw_html: str) -> str:
    if not raw_html:
        return ""
    extractor = _PlainTextExtractor()
    extractor.feed(raw_html)
    extractor.close()
    return extractor.get_text()


def _fold_with_offsets(text: str) -> tuple[str, list[int]]:
    """Return accent-folded casefolded string and per-char source index map."""
    folded_chars: list[str] = []
    offsets: list[int] = []
    for idx, ch in enumerate(text):
        decomposed = unicodedata.normalize("NFKD", ch)
        for part in decomposed:
            if unicodedata.combining(part):
                continue
            for lowered in part.casefold():
                folded_chars.append(lowered)
                offsets.append(idx)
    return "".join(folded_chars), offsets


def _fold_text(text: str) -> str:
    folded, _ = _fold_with_offsets(text)
    return folded


def _matches_all_tokens(haystack_text: str, tokens: list[str]) -> bool:
    folded = _fold_text(haystack_text)
    return all(token in folded for token in tokens)


def _build_excerpt(plain_text: str, tokens: list[str], *, window: int = EXCERPT_WINDOW_CHARS) -> str:
    cleaned = _WHITESPACE_RE.sub(" ", plain_text).strip()
    if not cleaned:
        return ""
    if len(cleaned) <= window:
        return cleaned

    folded, offsets = _fold_with_offsets(cleaned)
    hit_pos = -1
    for token in tokens:
        idx = folded.find(token)
        if idx != -1 and (hit_pos == -1 or idx < hit_pos):
            hit_pos = idx

    if hit_pos == -1 or not offsets:
        return cleaned[: window - 1].rstrip() + "…"

    char_pos = offsets[min(hit_pos, len(offsets) - 1)]
    half = window // 2
    start = max(0, char_pos - half)
    end = min(len(cleaned), start + window)
    if end == len(cleaned):
        start = max(0, end - window)

    if start > 0:
        space_after = cleaned.find(" ", start)
        if space_after != -1 and space_after < char_pos:
            start = space_after + 1
    if end < len(cleaned):
        space_before = cleaned.rfind(" ", start, end)
        if space_before > char_pos:
            end = space_before

    snippet = cleaned[start:end].strip()
    if start > 0:
        snippet = "…" + snippet
    if end < len(cleaned):
        snippet = snippet + "…"
    return snippet


def _safe_load_doc(loader: Any) -> Any | None:
    try:
        return loader()
    except (PathTraversalError, FileNotFoundError, MarkdownError, OSError):
        return None


def _match_markdown_session_doc(
    *,
    doc_type: str,
    rel_path: str,
    course_root: Path,
    parser: Any,
    labels: RenderLabels,
    badge: str,
    session: Any,
    slug_quoted: str,
    sid_quoted: str,
    tokens: list[str],
    lang: str,
    extra_text_fn: Any | None = None,
) -> dict[str, str] | None:
    """Parse, search, and format a single Session Markdown item (lesson/lab/solution)."""
    doc = _safe_load_doc(
        lambda: parser(
            resolve_safe_path(course_root, rel_path, must_exist=True),
            course_root,
            render_labels=labels,
        )
    )
    if doc is None:
        return None
    plain_body = _html_to_plain_text(doc.html)
    title_text = doc.title or session.title
    extra_text = extra_text_fn(doc) if extra_text_fn is not None else (getattr(doc, "summary", None) or "")
    searchable = " ".join(
        part
        for part in (badge, session.title, session.subtitle, title_text, extra_text, plain_body)
        if part
    )
    if not _matches_all_tokens(searchable, tokens):
        return None
    return {
        "title": f"{badge} — {title_text}",
        "type": doc_type,
        "badge": t(lang, f"session.tab_{doc_type}"),
        "url": f"/c/{slug_quoted}/session/{sid_quoted}?tab={doc_type}",
        "excerpt": _build_excerpt(plain_body or extra_text or session.subtitle or "", tokens),
        "meta": badge,
    }


def _match_notebook_session_doc(
    *,
    doc_type: str,
    notebook_path: str,
    instructions_path: str | None,
    course_root: Path,
    labels: RenderLabels,
    badge: str,
    session: Any,
    slug_quoted: str,
    sid_quoted: str,
    tokens: list[str],
    lang: str,
) -> dict[str, str] | None:
    """Parse, search, and format a Session Python Notebook (and optional lab instructions)."""
    nb_doc = _safe_load_doc(
        lambda: parse_notebook(
            resolve_safe_path(course_root, notebook_path, must_exist=True),
            course_root,
            render_labels=labels,
        )
    )
    instructions_doc = (
        _safe_load_doc(
            lambda: parse_lab(
                resolve_safe_path(course_root, instructions_path, must_exist=True),
                course_root,
                render_labels=labels,
            )
        )
        if instructions_path is not None
        else None
    )
    if nb_doc is None and instructions_doc is None:
        return None

    nb_plain = _html_to_plain_text(nb_doc.markdown_html) if nb_doc is not None else ""
    instructions_plain = (
        _html_to_plain_text(instructions_doc.html) if instructions_doc is not None else ""
    )
    commands_text = (
        " ".join(f"{c.label} {c.command}" for c in instructions_doc.commands)
        if instructions_doc is not None
        else ""
    )
    title_text = (
        (nb_doc.title if nb_doc is not None else None)
        or (instructions_doc.title if instructions_doc is not None else None)
        or session.title
    )
    searchable = " ".join(
        part
        for part in (
            badge,
            session.title,
            session.subtitle,
            title_text,
            commands_text,
            nb_plain,
            instructions_plain,
        )
        if part
    )
    if not _matches_all_tokens(searchable, tokens):
        return None
    excerpt_source = " ".join(part for part in (nb_plain, instructions_plain) if part)
    return {
        "title": f"{badge} — {title_text}",
        "type": doc_type,
        "badge": t(lang, f"session.tab_{doc_type}"),
        "url": f"/c/{slug_quoted}/session/{sid_quoted}?tab={doc_type}",
        "excerpt": _build_excerpt(
            excerpt_source or commands_text or session.subtitle or "",
            tokens,
        ),
        "meta": badge,
    }


def _balance_group_results(
    candidates: list[tuple[str, str, list[dict[str, str]]]],
    *,
    max_total: int = MAX_TOTAL_ITEMS,
) -> list[dict[str, Any]]:
    """Allocate ``max_total`` slots fairly across non-empty groups so none is starved."""
    non_empty = [(key, label, items) for key, label, items in candidates if items]
    if not non_empty or max_total <= 0:
        return []

    allocations = {key: 0 for key, _, _ in non_empty}
    remaining = max_total
    active = list(non_empty)
    while remaining > 0 and active:
        share = max(1, remaining // len(active))
        next_active: list[tuple[str, str, list[dict[str, str]]]] = []
        for key, label, items in active:
            if remaining <= 0:
                break
            already = allocations[key]
            avail = len(items) - already
            if avail <= 0:
                continue
            grant = min(avail, share, remaining)
            allocations[key] += grant
            remaining -= grant
            if len(items) - allocations[key] > 0:
                next_active.append((key, label, items))
        active = next_active

    return [
        {"key": key, "label": label, "items": items[: allocations[key]]}
        for key, label, items in non_empty
        if allocations[key] > 0
    ]


def _search_session_items(
    *,
    course_slug: str,
    course_root: Path,
    manifest: Any,
    matrix: dict[str, dict[str, bool]],
    can_bypass_drip: bool,
    tokens: list[str],
    lang: str,
) -> list[dict[str, str]]:
    labels = build_render_labels(lang)
    results: list[dict[str, str]] = []
    slug_quoted = quote(course_slug, safe="")

    for index, session in enumerate(manifest.sessions, start=1):
        if len(results) >= MAX_ITEMS_PER_GROUP:
            break
        badge = session.label or t(lang, "session.badge", index=index)
        session_matrix = matrix.get(session.id, {})
        sid_quoted = quote(session.id, safe="")

        def _is_open(ct: str, sm: dict[str, bool] = session_matrix) -> bool:
            return can_bypass_drip or bool(sm.get(ct, False))

        # Lesson
        if session.lesson and _is_open("lesson"):
            hit = _match_markdown_session_doc(
                doc_type="lesson",
                rel_path=session.lesson,
                course_root=course_root,
                parser=parse_lesson,
                labels=labels,
                badge=badge,
                session=session,
                slug_quoted=slug_quoted,
                sid_quoted=sid_quoted,
                tokens=tokens,
                lang=lang,
            )
            if hit is not None:
                results.append(hit)

        # Lab (Markdown or Python Notebook + optional Markdown instructions)
        lab_nb_path = session.lab_notebook_path()
        lab_md_path = session.lab_markdown_path()
        if len(results) < MAX_ITEMS_PER_GROUP and _is_open("lab"):
            if lab_nb_path is not None:
                hit = _match_notebook_session_doc(
                    doc_type="lab",
                    notebook_path=lab_nb_path,
                    instructions_path=lab_md_path,
                    course_root=course_root,
                    labels=labels,
                    badge=badge,
                    session=session,
                    slug_quoted=slug_quoted,
                    sid_quoted=sid_quoted,
                    tokens=tokens,
                    lang=lang,
                )
                if hit is not None:
                    results.append(hit)
            elif lab_md_path is not None:
                hit = _match_markdown_session_doc(
                    doc_type="lab",
                    rel_path=lab_md_path,
                    course_root=course_root,
                    parser=parse_lab,
                    labels=labels,
                    badge=badge,
                    session=session,
                    slug_quoted=slug_quoted,
                    sid_quoted=sid_quoted,
                    tokens=tokens,
                    lang=lang,
                    extra_text_fn=lambda d: " ".join(f"{c.label} {c.command}" for c in d.commands),
                )
                if hit is not None:
                    results.append(hit)

        # Slides (titles & safe deck metadata only — never speaker notes or raw HTML body)
        if len(results) < MAX_ITEMS_PER_GROUP and session.slides is not None and _is_open("slides"):
            slides_doc = _safe_load_doc(
                lambda s=session: parse_slides(s.slides, course_root)
            )
            meta_title = ""
            extra_parts: list[str] = []
            if slides_doc is not None:
                raw_title = slides_doc.metadata.get("title")
                if isinstance(raw_title, str) and raw_title.strip():
                    meta_title = raw_title.strip()
                if slides_doc.header:
                    extra_parts.append(slides_doc.header)
                if slides_doc.footer:
                    extra_parts.append(slides_doc.footer)
                if slides_doc.theme:
                    extra_parts.append(slides_doc.theme)
            title_text = meta_title or session.title
            searchable = " ".join(
                part for part in (badge, session.title, session.subtitle, title_text, *extra_parts) if part
            )
            if _matches_all_tokens(searchable, tokens):
                results.append(
                    {
                        "title": f"{badge} — {title_text}",
                        "type": "slides",
                        "badge": t(lang, "session.tab_slides"),
                        "url": f"/c/{slug_quoted}/session/{sid_quoted}?tab=slides",
                        "excerpt": _build_excerpt(session.subtitle or " ".join(extra_parts) or title_text, tokens),
                        "meta": badge,
                    }
                )

        # Quiz (only when unlocked or privileged; title/session metadata only — never answers/explanations/prompts)
        if len(results) < MAX_ITEMS_PER_GROUP and session.quiz and _is_open("quiz"):
            quiz_doc = _safe_load_doc(
                lambda s=session: parse_quiz(
                    resolve_safe_path(course_root, s.quiz, must_exist=True),
                    course_root=course_root,
                    strict=False,
                )
            )
            if quiz_doc is not None:
                title_text = quiz_doc.title or f"{t(lang, 'session.tab_quiz')} — {session.title}"
                searchable = " ".join(
                    part for part in (badge, session.title, session.subtitle, title_text) if part
                )
                if _matches_all_tokens(searchable, tokens):
                    results.append(
                        {
                            "title": f"{badge} — {title_text}",
                            "type": "quiz",
                            "badge": t(lang, "session.tab_quiz"),
                            "url": f"/c/{slug_quoted}/session/{sid_quoted}?tab=quiz",
                            "excerpt": _build_excerpt(session.subtitle or title_text, tokens),
                            "meta": badge,
                        }
                    )

        # Solution (strictly Drip-gated; Markdown or Python Notebook)
        solution_nb_path = session.solution_notebook_path()
        solution_md_path = session.solution_markdown_path()
        if len(results) < MAX_ITEMS_PER_GROUP and _is_open("solution"):
            if solution_nb_path is not None:
                hit = _match_notebook_session_doc(
                    doc_type="solution",
                    notebook_path=solution_nb_path,
                    instructions_path=None,
                    course_root=course_root,
                    labels=labels,
                    badge=badge,
                    session=session,
                    slug_quoted=slug_quoted,
                    sid_quoted=sid_quoted,
                    tokens=tokens,
                    lang=lang,
                )
                if hit is not None:
                    results.append(hit)
            elif solution_md_path is not None:
                hit = _match_markdown_session_doc(
                    doc_type="solution",
                    rel_path=solution_md_path,
                    course_root=course_root,
                    parser=parse_solution,
                    labels=labels,
                    badge=badge,
                    session=session,
                    slug_quoted=slug_quoted,
                    sid_quoted=sid_quoted,
                    tokens=tokens,
                    lang=lang,
                )
                if hit is not None:
                    results.append(hit)

    return results


@router.get("/api/c/{slug}/search")
async def search_course(
    request: Request,
    slug: str,
    q: str = Query(default="", max_length=200),
) -> JSONResponse:
    """Search accessible content within a Course, strictly honoring Drip Content and Role."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        raise HTTPException(status_code=401, detail=t(manifest.language, "errors.message_401"))

    cleaned_query = q.strip()
    if not cleaned_query:
        return JSONResponse(
            status_code=200,
            content={"query": "", "too_short": False, "total": 0, "groups": []},
        )
    if len(cleaned_query) < MIN_QUERY_LENGTH:
        return JSONResponse(
            status_code=200,
            content={"query": cleaned_query, "too_short": True, "total": 0, "groups": []},
        )

    tokens = _fold_text(cleaned_query).split()
    if not tokens:
        return JSONResponse(
            status_code=200,
            content={"query": cleaned_query, "too_short": True, "total": 0, "groups": []},
        )

    lang = manifest.language
    course_root = state.sync_service.resolve_course_root(course)
    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    slug_quoted = quote(course.slug, safe="")

    session_items = _search_session_items(
        course_slug=course.slug,
        course_root=course_root,
        manifest=manifest,
        matrix=matrix,
        can_bypass_drip=perms.can_bypass_drip,
        tokens=tokens,
        lang=lang,
    )

    labels = build_render_labels(lang)
    resource_items: list[dict[str, str]] = []
    collection_items: list[dict[str, str]] = []

    if manifest.resources is not None:
        for page_cfg in manifest.resources.pages:
            if len(resource_items) >= MAX_ITEMS_PER_GROUP:
                break
            page_doc = _safe_load_doc(
                lambda p=page_cfg: parse_page(
                    resolve_safe_path(course_root, p.file, must_exist=True),
                    course_root,
                    render_labels=labels,
                )
            )
            if page_doc is None:
                continue
            title_text = page_doc.title or page_cfg.title
            desc_text = page_doc.description or page_cfg.description
            plain_body = _html_to_plain_text(page_doc.html)
            searchable = " ".join(part for part in (title_text, desc_text, plain_body) if part)
            if _matches_all_tokens(searchable, tokens):
                page_tab = quote(f"page-{page_cfg.id}", safe="")
                resource_items.append(
                    {
                        "title": title_text,
                        "type": "page",
                        "badge": t(lang, "search.type_page"),
                        "url": f"/c/{slug_quoted}/resources?tab={page_tab}",
                        "excerpt": _build_excerpt(plain_body or desc_text, tokens),
                        "meta": t(lang, "resources.heading"),
                    }
                )

        for coll_cfg in manifest.resources.collections:
            if len(collection_items) >= MAX_ITEMS_PER_GROUP:
                break
            coll_doc = _safe_load_doc(
                lambda c=coll_cfg: parse_collection(
                    resolve_safe_path(course_root, c.dir, must_exist=True),
                    course_root,
                    strict=False,
                    render_labels=labels,
                )
            )
            if coll_doc is None:
                continue
            coll_tab = quote(f"coll-{coll_cfg.id}", safe="")
            for item in search_collection(coll_doc, cleaned_query):
                if len(collection_items) >= MAX_ITEMS_PER_GROUP:
                    break
                item_plain = _html_to_plain_text(item.html)
                snippet_source = item.summary or item_plain
                if item_plain and any(tok in _fold_text(item_plain) for tok in tokens):
                    snippet_source = item_plain
                collection_items.append(
                    {
                        "title": item.title,
                        "type": "collection",
                        "badge": item.category or coll_cfg.title,
                        "url": f"/c/{slug_quoted}/resources?tab={coll_tab}&item={quote(item.id, safe='')}",
                        "excerpt": _build_excerpt(snippet_source, tokens),
                        "meta": f"{coll_cfg.title} · {item.id}",
                    }
                )

    groups = _balance_group_results(
        [
            ("sessions", t(lang, "search.group_sessions"), session_items),
            ("resources", t(lang, "search.group_resources"), resource_items),
            ("collections", t(lang, "search.group_collections"), collection_items),
        ],
        max_total=MAX_TOTAL_ITEMS,
    )

    total = sum(len(g["items"]) for g in groups)
    return JSONResponse(
        status_code=200,
        content={
            "query": cleaned_query,
            "too_short": False,
            "total": total,
            "groups": groups,
        },
    )
