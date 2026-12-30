"""Portable SQLAlchemy 2.x ORM models scoped by ``course_slug``."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from polymd.db.base import Base

ContentType = Literal["lesson", "slides", "lab", "quiz", "solution"]
CONTENT_TYPES: tuple[ContentType, ...] = ("lesson", "slides", "lab", "quiz", "solution")
SyncSourceType = Literal["git", "local"]
SyncStatus = Literal["ok", "error", "local"]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class QuizSubmission(Base):
    """Persisted, server-graded student quiz or final exam attempt."""

    __tablename__ = "quiz_submissions"
    __table_args__ = (
        Index(
            "uq_quiz_submissions_single_attempt",
            "course_slug",
            "student_key",
            "quiz_id",
            unique=True,
            sqlite_where=text("is_single_attempt = 1"),
            postgresql_where=text("is_single_attempt = true"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_slug: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    student_name: Mapped[str] = mapped_column(String(120), nullable=False)
    student_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    quiz_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    is_single_attempt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    total: Mapped[float] = mapped_column(Float, nullable=False)
    percentage: Mapped[float] = mapped_column(Float, nullable=False)
    answers_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )


class DripState(Base):
    """Per-course, per-session, per-content-type Drip Content visibility flag."""

    __tablename__ = "drip_states"
    __table_args__ = (
        UniqueConstraint(
            "course_slug",
            "session_id",
            "content_type",
            name="uq_drip_states_course_session_type",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_slug: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(String(128), nullable=False)
    content_type: Mapped[str] = mapped_column(String(32), nullable=False)
    is_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )


class CourseSyncState(Base):
    """Persisted synchronization status for a registered Course."""

    __tablename__ = "course_sync_states"

    course_slug: Mapped[str] = mapped_column(String(128), primary_key=True)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    last_synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
