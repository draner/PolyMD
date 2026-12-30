"""Platform-level routes: healthcheck and root course catalog."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from polymd.web.deps import get_state, load_cached_manifest, render_template

router = APIRouter()


@dataclass(frozen=True)
class CatalogCourseCard:
    """View model for a single listed course card on ``GET /``."""

    slug: str
    title: str
    code: str
    subtitle: str
    description: str
    organization: str
    duration: str
    language: str
    accent: str
    mode: str
    source_type: str
    session_count: int
    manifest_available: bool


@router.get("/healthz", response_class=JSONResponse)
async def healthz() -> dict[str, str]:
    """Lightweight unauthenticated container healthcheck endpoint."""
    return {"status": "ok"}


@router.get("/", response_class=HTMLResponse)
async def catalog(request: Request) -> HTMLResponse:
    """Render the root catalog displaying only ``listed: true`` courses."""
    state = get_state(request)
    lang = state.config.platform.default_language
    cards: list[CatalogCourseCard] = []

    for course in state.config.listed_courses():
        manifest = load_cached_manifest(state, course)
        if manifest is not None:
            cards.append(
                CatalogCourseCard(
                    slug=course.slug,
                    title=manifest.title,
                    code=manifest.code,
                    subtitle=manifest.subtitle,
                    description=manifest.description,
                    organization=manifest.organization,
                    duration=manifest.duration,
                    language=manifest.language,
                    accent=manifest.theme.accent,
                    mode=course.access.mode,
                    source_type=course.source.type,
                    session_count=len(manifest.sessions),
                    manifest_available=True,
                )
            )
        else:
            cards.append(
                CatalogCourseCard(
                    slug=course.slug,
                    title=course.slug,
                    code="",
                    subtitle="",
                    description="",
                    organization="",
                    duration="",
                    language=lang,
                    accent="#1e3a8a",
                    mode=course.access.mode,
                    source_type=course.source.type,
                    session_count=0,
                    manifest_available=False,
                )
            )

    return render_template(
        request,
        "catalog.html",
        {
            "lang": lang,
            "courses": cards,
            "course_count": len(cards),
        },
    )
