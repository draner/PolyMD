"""Portable SQLAlchemy 2.x repository abstractions for PolyMD."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import cast

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from polymd.db.models import CourseSyncState, SyncSourceType, SyncStatus

_VALID_SOURCE_TYPES: frozenset[str] = frozenset({"git", "local"})
_VALID_SYNC_STATUSES: frozenset[str] = frozenset({"ok", "error", "local"})


def _ensure_utc(value: datetime) -> datetime:
    """Normalize naive or offset datetimes to timezone-aware UTC.

    SQLite returns naive datetimes even for ``DateTime(timezone=True)`` columns,
    so stored UTC timestamps are re-attached to ``datetime.UTC`` on read.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass(frozen=True)
class CourseSyncStateRecord:
    """Immutable DTO representing a course synchronization state row."""

    course_slug: str
    source_type: SyncSourceType
    commit_sha: str | None
    status: SyncStatus
    last_synced_at: datetime
    last_error: str | None


def _to_sync_record(row: CourseSyncState) -> CourseSyncStateRecord:
    return CourseSyncStateRecord(
        course_slug=row.course_slug,
        source_type=cast(SyncSourceType, row.source_type),
        commit_sha=row.commit_sha,
        status=cast(SyncStatus, row.status),
        last_synced_at=_ensure_utc(row.last_synced_at),
        last_error=row.last_error,
    )


class SyncStateRepository:
    """Repository managing ``course_sync_states`` scoped by ``course_slug``."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def upsert_state(
        self,
        course_slug: str,
        source_type: SyncSourceType,
        status: SyncStatus,
        *,
        commit_sha: str | None = None,
        last_error: str | None = None,
        last_synced_at: datetime | None = None,
    ) -> CourseSyncStateRecord:
        """Insert or update the synchronization state for ``course_slug``."""
        if not course_slug or not course_slug.strip():
            raise ValueError("course_slug must be a non-empty string.")
        if source_type not in _VALID_SOURCE_TYPES:
            raise ValueError(
                f"Invalid source_type {source_type!r}; expected one of {sorted(_VALID_SOURCE_TYPES)}."
            )
        if status not in _VALID_SYNC_STATUSES:
            raise ValueError(
                f"Invalid status {status!r}; expected one of {sorted(_VALID_SYNC_STATUSES)}."
            )

        synced_at = _ensure_utc(last_synced_at) if last_synced_at is not None else datetime.now(UTC)

        with self._session_factory() as session:
            row = session.get(CourseSyncState, course_slug)
            if row is None:
                row = CourseSyncState(
                    course_slug=course_slug,
                    source_type=source_type,
                    commit_sha=commit_sha,
                    status=status,
                    last_synced_at=synced_at,
                    last_error=last_error,
                )
                session.add(row)
            else:
                row.source_type = source_type
                row.commit_sha = commit_sha
                row.status = status
                row.last_synced_at = synced_at
                row.last_error = last_error
            session.commit()
            session.refresh(row)
            return _to_sync_record(row)

    def get_state(self, course_slug: str) -> CourseSyncStateRecord | None:
        """Return the synchronization state for ``course_slug``, or ``None``."""
        with self._session_factory() as session:
            row = session.get(CourseSyncState, course_slug)
            return _to_sync_record(row) if row is not None else None

    def list_states(self) -> list[CourseSyncStateRecord]:
        """Return all synchronization states sorted by ``course_slug``."""
        with self._session_factory() as session:
            stmt = select(CourseSyncState).order_by(CourseSyncState.course_slug.asc())
            rows = session.scalars(stmt).all()
            return [_to_sync_record(row) for row in rows]
