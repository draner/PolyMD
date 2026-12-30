"""FastAPI application factory, lifecycle management, and security middleware."""

from __future__ import annotations

import threading
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException

from polymd import __version__
from polymd.auth import (
    DEFAULT_LOCKOUT_COOLDOWN_SECONDS,
    DEFAULT_LOCKOUT_MAX_FAILURES,
    DEFAULT_LOGIN_RATE_LIMIT,
    DEFAULT_QUIZ_RATE_LIMIT,
    DEFAULT_WEBHOOK_RATE_LIMIT,
    LoginLockout,
    SlidingWindowRateLimiter,
    ensure_auth_config,
)
from polymd.config import (
    CourseManifest,
    PolymdConfig,
    RuntimeSettings,
    build_default_database_url,
    load_settings,
)
from polymd.db import (
    DripRepository,
    QuizRepository,
    SyncStateRepository,
    create_db_engine,
    create_session_factory,
    run_migrations,
)
from polymd.i18n import t
from polymd.sync import CourseSyncService
from polymd.web.deps import create_templates, render_template
from polymd.web.routes import (
    admin_router,
    course_router,
    downloads_router,
    platform_router,
    quiz_router,
    resources_router,
    search_router,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


@dataclass
class AppState:
    """Typed container storing shared PolyMD services on ``app.state.polymd``."""

    config: PolymdConfig
    settings: RuntimeSettings
    auth_secret_key: str
    engine: Engine
    session_factory: sessionmaker[Session]
    sync_repo: SyncStateRepository
    quiz_repo: QuizRepository
    drip_repo: DripRepository
    sync_service: CourseSyncService
    login_lockout: LoginLockout
    login_limiter: SlidingWindowRateLimiter
    quiz_limiter: SlidingWindowRateLimiter
    webhook_limiter: SlidingWindowRateLimiter
    manifest_cache: dict[str, CourseManifest] = field(default_factory=dict)
    manifest_lock: threading.Lock = field(default_factory=threading.Lock)


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> Response:
        if request.url.path.startswith("/api/"):
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        state: AppState = request.app.state.polymd
        lang = state.config.platform.default_language
        status_code = exc.status_code
        known_codes = {400, 401, 403, 404, 429, 500}
        lookup_code = status_code if status_code in known_codes else 500
        return render_template(
            request,
            "error.html",
            {
                "lang": lang,
                "status_code": status_code,
                "error_title": t(lang, f"errors.code_{lookup_code}"),
                "error_message": (
                    str(exc.detail)
                    if exc.detail and status_code not in {404, 500}
                    else t(lang, f"errors.message_{lookup_code}")
                ),
            },
            status_code=status_code,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, _exc: Exception) -> Response:
        if request.url.path.startswith("/api/"):
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal server error"},
            )
        state: AppState = request.app.state.polymd
        lang = state.config.platform.default_language
        return HTMLResponse(
            content=render_template(
                request,
                "error.html",
                {
                    "lang": lang,
                    "status_code": 500,
                    "error_title": t(lang, "errors.code_500"),
                    "error_message": t(lang, "errors.message_500"),
                },
                status_code=500,
            ).body,
            status_code=500,
        )


def create_app(
    config: PolymdConfig,
    settings: RuntimeSettings | None = None,
    *,
    database_url: str | None = None,
    sync_service: CourseSyncService | None = None,
    now_fn: Callable[[], float] | None = None,
    run_startup_sync: bool | None = None,
) -> FastAPI:
    """Create and configure the PolyMD FastAPI application.

    1. Validates authentication secrets via ``ensure_auth_config(settings)``.
    2. Runs Alembic migrations against the resolved ``DATABASE_URL``.
    3. Wires repositories, ``CourseSyncService``, rate limiters, and manifest cache.
    4. Runs ``sync_all`` on lifespan startup when configured and disposes the SQLAlchemy
       engine cleanly on shutdown.
    """
    resolved_settings = settings if settings is not None else load_settings()
    auth_secret_key = ensure_auth_config(resolved_settings)

    db_url = (
        database_url
        or resolved_settings.database_url
        or build_default_database_url(config.platform.data_dir)
    )
    run_migrations(db_url)

    engine = create_db_engine(db_url)
    session_factory = create_session_factory(engine)
    sync_repo = SyncStateRepository(session_factory)
    quiz_repo = QuizRepository(session_factory)
    drip_repo = DripRepository(session_factory)
    resolved_sync_service = (
        sync_service
        if sync_service is not None
        else CourseSyncService(
            config.platform.data_dir,
            sync_repo,
            timeout_seconds=config.platform.sync_timeout_seconds,
        )
    )

    clock = now_fn if now_fn is not None else time.monotonic
    state = AppState(
        config=config,
        settings=resolved_settings,
        auth_secret_key=auth_secret_key,
        engine=engine,
        session_factory=session_factory,
        sync_repo=sync_repo,
        quiz_repo=quiz_repo,
        drip_repo=drip_repo,
        sync_service=resolved_sync_service,
        login_lockout=LoginLockout(
            max_failures=DEFAULT_LOCKOUT_MAX_FAILURES,
            cooldown_seconds=DEFAULT_LOCKOUT_COOLDOWN_SECONDS,
            now_fn=clock,
        ),
        login_limiter=SlidingWindowRateLimiter(
            DEFAULT_LOGIN_RATE_LIMIT[0],
            DEFAULT_LOGIN_RATE_LIMIT[1],
            now_fn=clock,
        ),
        quiz_limiter=SlidingWindowRateLimiter(
            DEFAULT_QUIZ_RATE_LIMIT[0],
            DEFAULT_QUIZ_RATE_LIMIT[1],
            now_fn=clock,
        ),
        webhook_limiter=SlidingWindowRateLimiter(
            DEFAULT_WEBHOOK_RATE_LIMIT[0],
            DEFAULT_WEBHOOK_RATE_LIMIT[1],
            now_fn=clock,
        ),
    )

    should_sync = (
        run_startup_sync if run_startup_sync is not None else config.platform.sync_on_startup
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if should_sync and state.config.courses:
            state.sync_service.sync_all(state.config)
            with state.manifest_lock:
                state.manifest_cache.clear()
        try:
            yield
        finally:
            state.engine.dispose()

    app = FastAPI(
        title=config.platform.title,
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.polymd = state
    app.state.templates = create_templates()

    @app.middleware("http")
    async def security_headers_middleware(
        request: Request,
        call_next: Callable[[Request], object],
    ) -> Response:
        response: Response = await call_next(request)  # type: ignore[misc]
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        # SAMEORIGIN is required so precompiled Marp slide HTML loads inside the slide iframe.
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.url.path.startswith("/static/"):
            # Always revalidate (ETag/Last-Modified) so CSS/JS edits show up without a hard reload.
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(platform_router)
    app.include_router(course_router)
    app.include_router(downloads_router)
    app.include_router(quiz_router)
    app.include_router(admin_router)
    app.include_router(resources_router)
    app.include_router(search_router)
    _register_error_handlers(app)

    return app
