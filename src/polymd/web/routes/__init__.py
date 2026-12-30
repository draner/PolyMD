"""FastAPI route modules for PolyMD."""

from polymd.web.routes.course import router as course_router
from polymd.web.routes.downloads import router as downloads_router
from polymd.web.routes.platform import router as platform_router
from polymd.web.routes.quiz import router as quiz_router
from polymd.web.routes.resources import router as resources_router

__all__ = [
    "course_router",
    "downloads_router",
    "platform_router",
    "quiz_router",
    "resources_router",
]
