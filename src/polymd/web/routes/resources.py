"""Optional course Resources and Assessments HTML routes and Collection search API."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from statistics import median
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from polymd.config import PathTraversalError, resolve_safe_path
from polymd.i18n import t
from polymd.markdown import (
    CohortReportDocument,
    CohortSummary,
    CollectionDocument,
    CollectionItem,
    MarkdownError,
    PageDocument,
    QuizDocument,
    detect_rich_assets,
    parse_cohort_report,
    parse_collection,
    parse_page,
    parse_quiz,
    search_collection,
)
from polymd.web.deps import (
    build_course_context,
    build_course_login_redirect,
    build_render_labels,
    ensure_course_drip_defaults,
    get_course_permissions,
    get_state,
    render_template,
    require_course_and_manifest,
    rewrite_relative_image_urls,
)
from polymd.web.routes.quiz import FINAL_EXAM_QUIZ_ID

router = APIRouter()


@dataclass(frozen=True)
class ResourcePageView:
    """View model for a single reference ``page`` on ``GET /c/{slug}/resources``."""

    id: str
    title: str
    description: str
    doc: PageDocument
    download_url: str


@dataclass(frozen=True)
class CollectionItemView:
    """View model for one Collection item rendered initially in HTML."""

    id: str
    title: str
    category: str
    tags: tuple[str, ...]
    summary: str
    metadata: dict[str, str]
    rel_path: str
    html: str
    download_url: str


@dataclass(frozen=True)
class CollectionView:
    """View model for a searchable ``collection`` explorer on ``GET /c/{slug}/resources``."""

    id: str
    title: str
    description: str
    category_label: str
    categories: tuple[str, ...]
    tags: tuple[str, ...]
    items: tuple[CollectionItemView, ...]
    search_url: str


@dataclass(frozen=True)
class CriterionScoreBarView:
    """Score bar data for a single evaluation criterion on a TeamReport card."""

    key: str
    label: str
    score: float
    max_score: float
    percentage: float


@dataclass(frozen=True)
class TeamReportCardView:
    """View model for one ranked Cohort Report entry."""

    id: str
    name: str
    subtitle: str
    members: tuple[str, ...]
    rank: int
    final_score: float
    max_score: float
    percentage: float
    bonus: float
    level: str
    criterion_bars: tuple[CriterionScoreBarView, ...]
    html: str
    download_url: str


@dataclass(frozen=True)
class CohortReportDashboardView:
    """View model for the Cohort Report section on ``GET /c/{slug}/assessments``."""

    title: str | None
    summary: CohortSummary
    reports: tuple[TeamReportCardView, ...]
    team_count: int = 0
    average_score: float = 0.0
    best_score: float = 0.0
    median_score: float = 0.0


def _collection_item_download_url(slug: str, collection_id: str, filename: str) -> str:
    return f"/c/{slug}/download/collection/{collection_id}/{quote(filename, safe='/')}"


def _to_item_view(slug: str, collection_id: str, item: CollectionItem) -> CollectionItemView:
    return CollectionItemView(
        id=item.id,
        title=item.title,
        category=item.category,
        tags=item.tags,
        summary=item.summary,
        metadata=item.metadata,
        rel_path=item.filename,
        html=item.html,
        download_url=_collection_item_download_url(slug, collection_id, item.filename),
    )


def _load_collection_doc(
    course_root_rel_dir: str,
    course_root: Path,
    lang: str,
) -> CollectionDocument:
    try:
        safe_dir = resolve_safe_path(course_root, course_root_rel_dir, must_exist=True)
        return parse_collection(
            safe_dir, course_root, strict=False, render_labels=build_render_labels(lang)
        )
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.message_404")) from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail=t(lang, "errors.message_500")) from exc


def _load_page_doc(
    course_root: Path,
    rel_path: str,
    lang: str,
    *,
    course_slug: str,
) -> PageDocument:
    try:
        safe_page = resolve_safe_path(course_root, rel_path, must_exist=True)
        doc = parse_page(safe_page, course_root, render_labels=build_render_labels(lang))
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.message_404")) from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail=t(lang, "errors.message_500")) from exc
    return replace(
        doc,
        html=rewrite_relative_image_urls(
            doc.html,
            course_slug=course_slug,
            doc_path=safe_page,
            course_root=course_root,
        ),
    )


def _load_quiz_doc(course_root: Path, rel_path: str, lang: str) -> QuizDocument:
    try:
        safe_quiz = resolve_safe_path(course_root, rel_path, must_exist=True)
        return parse_quiz(safe_quiz, course_root=course_root, strict=False)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.message_404")) from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail=t(lang, "errors.message_500")) from exc


def _pct(value: float, total: float) -> float:
    if total <= 0:
        return 0.0
    return round(min(100.0, max(0.0, (value / total) * 100.0)), 1)


def _load_report_dashboard(
    course_slug: str,
    course_root: Path,
    rel_dir: str,
    title: str | None,
    lang: str,
) -> CohortReportDashboardView:
    try:
        safe_dir = resolve_safe_path(course_root, rel_dir, must_exist=True)
        doc: CohortReportDocument = parse_cohort_report(
            safe_dir, course_root, render_labels=build_render_labels(lang)
        )
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.message_404")) from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail=t(lang, "errors.message_500")) from exc

    max_score = doc.summary.max_score
    cards: list[TeamReportCardView] = []
    for report in doc.reports:
        criterion_bars: list[CriterionScoreBarView] = []
        if doc.summary.criteria:
            for criterion in doc.summary.criteria:
                score_val = float(report.scores.get(criterion.key, 0.0))
                criterion_bars.append(
                    CriterionScoreBarView(
                        key=criterion.key,
                        label=criterion.label,
                        score=score_val,
                        max_score=criterion.max_score,
                        percentage=_pct(score_val, criterion.max_score),
                    )
                )
        cards.append(
            TeamReportCardView(
                id=report.id,
                name=report.name,
                subtitle=report.subtitle,
                members=report.members,
                rank=report.rank,
                final_score=report.final_score,
                max_score=max_score,
                percentage=_pct(report.final_score, max_score),
                bonus=report.bonus,
                level=report.level,
                criterion_bars=tuple(criterion_bars),
                html=report.html,
                download_url=f"/c/{course_slug}/download/report/{quote(report.id, safe='')}",
            )
        )

    scores = [card.final_score for card in cards]
    team_count = len(scores)
    avg_score = round(sum(scores) / team_count, 2) if team_count else 0.0
    best_score = round(max(scores), 2) if team_count else 0.0
    med_score = round(float(median(scores)), 2) if team_count else 0.0

    return CohortReportDashboardView(
        title=title,
        summary=doc.summary,
        reports=tuple(cards),
        team_count=team_count,
        average_score=avg_score,
        best_score=best_score,
        median_score=med_score,
    )


@router.get("/c/{slug}/resources", response_model=None)
async def course_resources(
    request: Request,
    slug: str,
    tab: str | None = Query(default=None),
    item: str | None = Query(default=None),
) -> Response:
    """Render optional Course ``resources.pages`` and ``resources.collections``."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    if not manifest.has_resources() or manifest.resources is None:
        raise HTTPException(status_code=404, detail=t(manifest.language, "errors.message_404"))

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    course_root = state.sync_service.resolve_course_root(course)
    pages: list[ResourcePageView] = []
    for page_cfg in manifest.resources.pages:
        page_doc = _load_page_doc(
            course_root, page_cfg.file, manifest.language, course_slug=course.slug
        )

        pages.append(
            ResourcePageView(
                id=page_cfg.id,
                title=page_doc.title or page_cfg.title,
                description=page_doc.description or page_cfg.description,
                doc=page_doc,
                download_url=f"/c/{course.slug}/download/page/{page_cfg.id}",
            )
        )

    collections: list[CollectionView] = []
    for coll_cfg in manifest.resources.collections:
        coll_doc = _load_collection_doc(coll_cfg.dir, course_root, manifest.language)
        collections.append(
            CollectionView(
                id=coll_cfg.id,
                title=coll_cfg.title,
                description=coll_cfg.description,
                category_label=coll_cfg.category_label
                or t(manifest.language, "resources.category_label"),
                categories=coll_doc.categories,
                tags=coll_doc.tags,
                items=tuple(
                    _to_item_view(course.slug, coll_cfg.id, coll_item)
                    for coll_item in coll_doc.items
                ),
                search_url=f"/api/c/{course.slug}/collections/{coll_cfg.id}/search",
            )
        )

    valid_tabs = [f"page-{p.id}" for p in pages] + [f"coll-{c.id}" for c in collections]
    requested_tab = (tab or "").strip()
    active_tab = requested_tab if requested_tab in valid_tabs else (valid_tabs[0] if valid_tabs else "")
    requested_item = (item or "").strip()
    selected_items: dict[str, str] = {}
    explicit_item_tabs: dict[str, bool] = {}
    for coll in collections:
        panel_key = f"coll-{coll.id}"
        item_ids = [it.id for it in coll.items]
        if active_tab == panel_key and requested_item and requested_item in item_ids:
            selected_items[coll.id] = requested_item
            explicit_item_tabs[coll.id] = True
        else:
            selected_items[coll.id] = item_ids[0] if item_ids else ""
            explicit_item_tabs[coll.id] = False

    context = build_course_context(request, course, manifest, perms, drip_matrix=matrix)
    context.update(
        {
            "resource_pages": pages,
            "collections": collections,
            "active_tab": active_tab,
            "selected_items": selected_items,
            "explicit_item_tabs": explicit_item_tabs,
        }
    )
    rich_fragments: list[str | None] = [page.doc.html for page in pages]
    for coll in collections:
        rich_fragments.extend(coll_item.html for coll_item in coll.items)
    needs_mermaid, needs_katex = detect_rich_assets(*rich_fragments)

    return render_template(
        request,
        "resources.html",
        context,
        use_legacy_css=False,
        needs_mermaid=needs_mermaid,
        needs_katex=needs_katex,
    )


@router.get("/api/c/{slug}/collections/{collection_id}/search")
async def search_course_collection(
    request: Request,
    slug: str,
    collection_id: str,
    q: str = Query(default=""),
    category: str | None = Query(default=None),
    tag: str | None = Query(default=None),
) -> JSONResponse:
    """Search and filter a Course Collection by accent-folded query, category, and tag."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        raise HTTPException(status_code=401, detail=t(manifest.language, "errors.message_401"))

    if manifest.resources is None:
        raise HTTPException(status_code=404, detail=t(manifest.language, "errors.message_404"))

    coll_cfg = next(
        (c for c in manifest.resources.collections if c.id == collection_id),
        None,
    )
    if coll_cfg is None:
        raise HTTPException(status_code=404, detail=t(manifest.language, "errors.message_404"))

    course_root = state.sync_service.resolve_course_root(course)
    coll_doc = _load_collection_doc(coll_cfg.dir, course_root, manifest.language)

    norm_category = category.strip() if category and category.strip() else None
    norm_tag = tag.strip() if tag and tag.strip() else None
    matches = search_collection(coll_doc, q, category=norm_category, tag=norm_tag)

    return JSONResponse(
        status_code=200,
        content={
            "collection_id": coll_cfg.id,
            "query": q,
            "category": norm_category,
            "tag": norm_tag,
            "count": len(matches),
            "items": [
                {
                    "id": item.id,
                    "title": item.title,
                    "category": item.category,
                    "tags": list(item.tags),
                    "summary": item.summary,
                    "metadata": item.metadata,
                    "rel_path": item.filename,
                    "html": item.html,
                    "download_url": _collection_item_download_url(
                        course.slug, coll_cfg.id, item.filename
                    ),
                }
                for item in matches
            ],
        },
    )


@router.get("/c/{slug}/assessments", response_model=None)
async def course_assessments(
    request: Request,
    slug: str,
    view: str | None = Query(default=None),
    team: str | None = Query(default=None),
) -> Response:
    """Render optional ``rubric``, ``peer_review``, ``final_exam``, and Cohort ``report`` dashboard."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        return build_course_login_redirect(request, course.slug)

    if not manifest.has_assessments() or manifest.assessments is None:
        raise HTTPException(status_code=404, detail=t(manifest.language, "errors.message_404"))

    course_root = state.sync_service.resolve_course_root(course)
    assess = manifest.assessments
    rubric_doc = (
        _load_page_doc(course_root, assess.rubric, manifest.language, course_slug=course.slug)
        if assess.rubric is not None
        else None
    )
    peer_review_doc = (
        _load_page_doc(
            course_root, assess.peer_review, manifest.language, course_slug=course.slug
        )
        if assess.peer_review is not None
        else None
    )
    final_exam_doc = (
        _load_quiz_doc(course_root, assess.final_exam, manifest.language)
        if assess.final_exam is not None
        else None
    )
    report_dashboard = (
        _load_report_dashboard(
            course.slug,
            course_root,
            assess.reports.dir,
            assess.reports.title,
            manifest.language,
        )
        if assess.reports is not None
        else None
    )

    available_views: list[str] = []
    if rubric_doc is not None:
        available_views.append("rubric")
    if peer_review_doc is not None:
        available_views.append("peer_review")
    if final_exam_doc is not None:
        available_views.append("final_exam")
    if report_dashboard is not None:
        available_views.append("reports")

    valid_team_ids = (
        [report.id for report in report_dashboard.reports]
        if report_dashboard is not None
        else []
    )
    norm_view = view.strip() if view else ""
    norm_team = team.strip() if team else ""
    has_valid_view = bool(norm_view) and norm_view in available_views
    has_valid_team = bool(norm_team) and norm_team in valid_team_ids

    if has_valid_view:
        active_view = norm_view
    elif has_valid_team and "reports" in available_views:
        active_view = "reports"
    elif available_views:
        active_view = available_views[0]
    else:
        active_view = ""

    active_team = (
        norm_team if (active_view == "reports" and has_valid_team) else "overview"
    )

    context = build_course_context(request, course, manifest, perms)
    context.update(
        {
            "rubric_doc": rubric_doc,
            "peer_review_doc": peer_review_doc,
            "quiz_doc": final_exam_doc,
            "quiz_id": FINAL_EXAM_QUIZ_ID,
            "quiz_submit_url": f"/api/c/{course.slug}/quiz/final/submit",
            "quiz_is_final": True,
            "report_dashboard": report_dashboard,
            "available_views": available_views,
            "valid_team_ids": valid_team_ids,
            "active_view": active_view,
            "active_team": active_team,
        }
    )
    assess_fragments: list[str | None] = [
        rubric_doc.html if rubric_doc is not None else None,
        peer_review_doc.html if peer_review_doc is not None else None,
    ]
    if final_exam_doc is not None:
        for question in final_exam_doc.questions:
            assess_fragments.append(question.prompt)
            assess_fragments.append(question.explanation)
            assess_fragments.extend(opt.text for opt in question.options)
    if report_dashboard is not None:
        assess_fragments.append(report_dashboard.summary.html)
        assess_fragments.extend(report.html for report in report_dashboard.reports)
    needs_mermaid, needs_katex = detect_rich_assets(*assess_fragments)

    return render_template(
        request,
        "assessments.html",
        context,
        use_legacy_css=False,
        needs_mermaid=needs_mermaid,
        needs_katex=needs_katex,
    )
