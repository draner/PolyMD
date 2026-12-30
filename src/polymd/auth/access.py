"""Strict course-scoped Role and permission resolution."""

from __future__ import annotations

from polymd.auth.models import CoursePermissions, Role, SessionPayload
from polymd.config import CourseEntry

_COURSE_SCOPED_ROLES = frozenset({Role.TEACHER, Role.DEMO, Role.STUDENT})
_DRIP_BYPASS_ROLES = frozenset({Role.SUPER_ADMIN, Role.TEACHER, Role.DEMO})
_COURSE_MANAGER_ROLES = frozenset({Role.SUPER_ADMIN, Role.TEACHER})


def resolve_course_role(
    course: CourseEntry,
    *,
    admin_session: SessionPayload | None = None,
    course_session: SessionPayload | None = None,
) -> Role | None:
    """Resolve the effective ``Role`` for ``course`` with strict cross-Course isolation.

    1. A valid ``super-admin`` session (``course_slug is None``) grants ``Role.SUPER_ADMIN``
       across all listed and unlisted Courses.
    2. Otherwise, a course-scoped session grants its role only if
       ``course_session.course_slug == course.slug``.
    3. Otherwise returns ``None``.
    """
    if (
        admin_session is not None
        and admin_session.role is Role.SUPER_ADMIN
        and admin_session.course_slug is None
    ):
        return Role.SUPER_ADMIN

    if (
        course_session is not None
        and course_session.role in _COURSE_SCOPED_ROLES
        and course_session.course_slug == course.slug
    ):
        return course_session.role

    return None


def check_course_permissions(
    course: CourseEntry,
    *,
    admin_session: SessionPayload | None = None,
    course_session: SessionPayload | None = None,
) -> CoursePermissions:
    """Derive capability flags for accessing ``course``."""
    role = resolve_course_role(
        course,
        admin_session=admin_session,
        course_session=course_session,
    )
    can_view = course.access.mode == "public" or role is not None
    return CoursePermissions(
        role=role,
        can_view_course=can_view,
        can_bypass_drip=role in _DRIP_BYPASS_ROLES,
        can_manage_course=role in _COURSE_MANAGER_ROLES,
        can_manage_platform=role is Role.SUPER_ADMIN,
    )
