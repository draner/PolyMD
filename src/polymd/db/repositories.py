"""Portable SQLAlchemy 2.x repository abstractions for PolyMD."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from polymd.db.exceptions import DuplicateSubmissionError
from polymd.db.models import (
    CONTENT_TYPES,
    ContentType,
    CourseSyncState,
    DripState,
    QuizSubmission,
    SyncSourceType,
    SyncStatus,
)
from polymd.db.normalize import normalize_student_key

_VALID_SOURCE_TYPES: frozenset[str] = frozenset({"git", "local"})
_VALID_SYNC_STATUSES: frozenset[str] = frozenset({"ok", "error", "local"})
_VALID_CONTENT_TYPES: frozenset[str] = frozenset(CONTENT_TYPES)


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


@dataclass(frozen=True)
class QuizSubmissionRecord:
    """Immutable DTO representing a persisted quiz submission row."""

    id: int
    course_slug: str
    student_name: str
    student_key: str
    quiz_id: str
    is_single_attempt: bool
    score: float
    total: float
    percentage: float
    answers_json: dict[str, Any]
    ip_address: str | None
    submitted_at: datetime


@dataclass(frozen=True)
class QuizStats:
    """Aggregated statistics over quiz submissions scoped by course (and optional quiz)."""

    attempt_count: int
    distinct_students: int
    avg_score: float
    min_score: float
    max_score: float
    avg_percentage: float
    min_percentage: float
    max_percentage: float
    per_question_accuracy: dict[str, float]


_QUIZ_CSV_HEADER: tuple[str, ...] = (
    "id",
    "course_slug",
    "quiz_id",
    "student_name",
    "student_key",
    "is_single_attempt",
    "score",
    "total",
    "percentage",
    "ip_address",
    "submitted_at",
    "answers_json",
)


def question_sort_key(key: str) -> tuple[int, int | str]:
    return (0, int(key)) if key.isdigit() else (1, key)


def _to_quiz_record(row: QuizSubmission) -> QuizSubmissionRecord:
    return QuizSubmissionRecord(
        id=row.id,
        course_slug=row.course_slug,
        student_name=row.student_name,
        student_key=row.student_key,
        quiz_id=row.quiz_id,
        is_single_attempt=row.is_single_attempt,
        score=row.score,
        total=row.total,
        percentage=row.percentage,
        answers_json=dict(row.answers_json),
        ip_address=row.ip_address,
        submitted_at=_ensure_utc(row.submitted_at),
    )


def _require_non_empty(value: str, field_name: str) -> None:
    if not value or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")


class QuizRepository:
    """Repository managing ``quiz_submissions`` scoped by ``course_slug``."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create_submission(
        self,
        *,
        course_slug: str,
        student_name: str,
        quiz_id: str,
        score: float,
        total: float,
        percentage: float,
        answers_json: dict[str, Any],
        is_single_attempt: bool = False,
        ip_address: str | None = None,
        submitted_at: datetime | None = None,
        student_key: str | None = None,
    ) -> QuizSubmissionRecord:
        """Persist a quiz submission, enforcing single-attempt uniqueness."""
        _require_non_empty(course_slug, "course_slug")
        _require_non_empty(student_name, "student_name")
        _require_non_empty(quiz_id, "quiz_id")

        resolved_key = (
            student_key if student_key is not None else normalize_student_key(student_name)
        )
        _require_non_empty(resolved_key, "student_key")
        ts = _ensure_utc(submitted_at) if submitted_at is not None else datetime.now(UTC)

        with self._session_factory() as session:
            row = QuizSubmission(
                course_slug=course_slug,
                student_name=student_name,
                student_key=resolved_key,
                quiz_id=quiz_id,
                is_single_attempt=is_single_attempt,
                score=float(score),
                total=float(total),
                percentage=float(percentage),
                answers_json=dict(answers_json),
                ip_address=ip_address,
                submitted_at=ts,
            )
            session.add(row)
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                if is_single_attempt:
                    raise DuplicateSubmissionError(
                        f"Student {resolved_key!r} has already submitted single-attempt "
                        f"quiz {quiz_id!r} in course {course_slug!r}."
                    ) from exc
                raise
            session.refresh(row)
            return _to_quiz_record(row)

    def has_submitted(self, course_slug: str, quiz_id: str, student_key: str) -> bool:
        """Return ``True`` if ``student_key`` has any submission for ``quiz_id`` in ``course_slug``."""
        _require_non_empty(course_slug, "course_slug")
        _require_non_empty(quiz_id, "quiz_id")
        with self._session_factory() as session:
            stmt = (
                select(QuizSubmission.id)
                .where(
                    QuizSubmission.course_slug == course_slug,
                    QuizSubmission.quiz_id == quiz_id,
                    QuizSubmission.student_key == student_key,
                )
                .limit(1)
            )
            return session.scalar(stmt) is not None

    def list_submissions(
        self, course_slug: str, quiz_id: str | None = None
    ) -> list[QuizSubmissionRecord]:
        """Return submissions for ``course_slug`` (optionally filtered by ``quiz_id``), newest first."""
        _require_non_empty(course_slug, "course_slug")
        with self._session_factory() as session:
            stmt = select(QuizSubmission).where(QuizSubmission.course_slug == course_slug)
            if quiz_id is not None:
                stmt = stmt.where(QuizSubmission.quiz_id == quiz_id)
            stmt = stmt.order_by(QuizSubmission.submitted_at.desc(), QuizSubmission.id.desc())
            rows = session.scalars(stmt).all()
            return [_to_quiz_record(row) for row in rows]

    def delete_submission(self, course_slug: str, submission_id: int) -> bool:
        """Delete a single submission only when both ``course_slug`` and ``submission_id`` match."""
        _require_non_empty(course_slug, "course_slug")
        with self._session_factory() as session:
            stmt = select(QuizSubmission).where(
                QuizSubmission.course_slug == course_slug,
                QuizSubmission.id == submission_id,
            )
            row = session.scalar(stmt)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True

    def get_stats(self, course_slug: str, quiz_id: str | None = None) -> QuizStats:
        """Compute aggregate statistics and per-question accuracy for ``course_slug``."""
        records = self.list_submissions(course_slug, quiz_id=quiz_id)
        if not records:
            return QuizStats(
                attempt_count=0,
                distinct_students=0,
                avg_score=0.0,
                min_score=0.0,
                max_score=0.0,
                avg_percentage=0.0,
                min_percentage=0.0,
                max_percentage=0.0,
                per_question_accuracy={},
            )

        scores = [r.score for r in records]
        percentages = [r.percentage for r in records]
        distinct_students = len({r.student_key for r in records})

        question_totals: dict[str, int] = {}
        question_correct: dict[str, int] = {}
        for record in records:
            correct_map = record.answers_json.get("correct")
            if not isinstance(correct_map, dict):
                continue
            for q_key, is_correct in correct_map.items():
                key = str(q_key)
                question_totals[key] = question_totals.get(key, 0) + 1
                if bool(is_correct):
                    question_correct[key] = question_correct.get(key, 0) + 1

        per_question_accuracy = {
            key: round((question_correct.get(key, 0) / question_totals[key]) * 100.0, 2)
            for key in sorted(question_totals, key=question_sort_key)
        }

        count = len(records)
        return QuizStats(
            attempt_count=count,
            distinct_students=distinct_students,
            avg_score=round(sum(scores) / count, 2),
            min_score=min(scores),
            max_score=max(scores),
            avg_percentage=round(sum(percentages) / count, 2),
            min_percentage=min(percentages),
            max_percentage=max(percentages),
            per_question_accuracy=per_question_accuracy,
        )

    def export_csv(self, course_slug: str, quiz_id: str | None = None) -> str:
        """Export submissions for ``course_slug`` as an RFC-4180 UTF-8 CSV string."""
        records = self.list_submissions(course_slug, quiz_id=quiz_id)
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\r\n")
        writer.writerow(_QUIZ_CSV_HEADER)
        for record in records:
            writer.writerow(
                [
                    record.id,
                    record.course_slug,
                    record.quiz_id,
                    record.student_name,
                    record.student_key,
                    "true" if record.is_single_attempt else "false",
                    record.score,
                    record.total,
                    record.percentage,
                    record.ip_address or "",
                    record.submitted_at.isoformat(),
                    json.dumps(record.answers_json, ensure_ascii=False, sort_keys=True),
                ]
            )
        return buffer.getvalue()


@dataclass(frozen=True)
class SessionDripSpec:
    """Lightweight session content specification decoupling ``db`` from ``config``."""

    session_id: str
    content_types: tuple[ContentType, ...] = CONTENT_TYPES


@dataclass(frozen=True)
class DripSummary:
    """Summary counts over configured Session Content Types for a Course."""

    total: int
    unlocked: int
    percentage: float
    by_type: dict[str, dict[str, int]]


def _validate_content_type(content_type: str) -> None:
    if content_type not in _VALID_CONTENT_TYPES:
        raise ValueError(
            f"Invalid content_type {content_type!r}; expected one of {list(CONTENT_TYPES)}."
        )


def _fetch_matrix(session: Session, course_slug: str) -> dict[str, dict[str, bool]]:
    stmt = (
        select(DripState)
        .where(DripState.course_slug == course_slug)
        .order_by(DripState.session_id.asc(), DripState.content_type.asc())
    )
    matrix: dict[str, dict[str, bool]] = {}
    for row in session.scalars(stmt).all():
        matrix.setdefault(row.session_id, {})[row.content_type] = bool(row.is_visible)
    return matrix


def _upsert_drip_row(
    session: Session,
    *,
    course_slug: str,
    session_id: str,
    content_type: str,
    is_visible: bool,
    updated_at: datetime,
) -> None:
    stmt = select(DripState).where(
        DripState.course_slug == course_slug,
        DripState.session_id == session_id,
        DripState.content_type == content_type,
    )
    row = session.scalar(stmt)
    if row is None:
        session.add(
            DripState(
                course_slug=course_slug,
                session_id=session_id,
                content_type=content_type,
                is_visible=is_visible,
                updated_at=updated_at,
            )
        )
    else:
        row.is_visible = is_visible
        row.updated_at = updated_at


class DripRepository:
    """Repository managing ``drip_states`` strictly scoped by ``course_slug``."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get_matrix(self, course_slug: str) -> dict[str, dict[str, bool]]:
        """Return ``{session_id: {content_type: is_visible}}`` for ``course_slug``."""
        _require_non_empty(course_slug, "course_slug")
        with self._session_factory() as session:
            return _fetch_matrix(session, course_slug)

    def initialize_defaults(
        self,
        course_slug: str,
        sessions: Sequence[SessionDripSpec],
        *,
        first_session_open: bool = True,
        unlock_all: bool = False,
    ) -> dict[str, dict[str, bool]]:
        """Lazily initialize default Drip Content rows only if none exist for ``course_slug``."""
        _require_non_empty(course_slug, "course_slug")
        now = datetime.now(UTC)
        with self._session_factory() as session:
            existing = session.scalar(
                select(DripState.id).where(DripState.course_slug == course_slug).limit(1)
            )
            if existing is not None:
                return _fetch_matrix(session, course_slug)

            for idx, spec in enumerate(sessions):
                _require_non_empty(spec.session_id, "session_id")
                for ct in spec.content_types:
                    _validate_content_type(ct)
                    is_visible = unlock_all or (
                        first_session_open and idx == 0 and ct != "solution"
                    )
                    session.add(
                        DripState(
                            course_slug=course_slug,
                            session_id=spec.session_id,
                            content_type=ct,
                            is_visible=is_visible,
                            updated_at=now,
                        )
                    )
            session.commit()
            return _fetch_matrix(session, course_slug)

    def set_visibility(
        self,
        course_slug: str,
        session_id: str,
        content_type: ContentType,
        is_visible: bool,
    ) -> bool:
        """Upsert visibility for one ``(course_slug, session_id, content_type)`` cell."""
        _require_non_empty(course_slug, "course_slug")
        _require_non_empty(session_id, "session_id")
        _validate_content_type(content_type)
        visible = bool(is_visible)
        now = datetime.now(UTC)
        with self._session_factory() as session:
            _upsert_drip_row(
                session,
                course_slug=course_slug,
                session_id=session_id,
                content_type=content_type,
                is_visible=visible,
                updated_at=now,
            )
            session.commit()
            return visible

    def set_session_visibility(
        self,
        course_slug: str,
        session_id: str,
        content_types: Sequence[ContentType],
        is_visible: bool,
    ) -> dict[str, dict[str, bool]]:
        """Atomically upsert visibility for all ``content_types`` of one Session."""
        _require_non_empty(course_slug, "course_slug")
        _require_non_empty(session_id, "session_id")
        validated_types: list[ContentType] = []
        for ct in content_types:
            _validate_content_type(ct)
            validated_types.append(ct)
        visible = bool(is_visible)
        now = datetime.now(UTC)
        with self._session_factory() as session:
            for ct in validated_types:
                _upsert_drip_row(
                    session,
                    course_slug=course_slug,
                    session_id=session_id,
                    content_type=ct,
                    is_visible=visible,
                    updated_at=now,
                )
            session.commit()
            return _fetch_matrix(session, course_slug)

    def _apply_preset(
        self,
        course_slug: str,
        sessions: Sequence[SessionDripSpec],
        predicate: Callable[[ContentType], bool],
    ) -> dict[str, dict[str, bool]]:
        _require_non_empty(course_slug, "course_slug")
        now = datetime.now(UTC)
        with self._session_factory() as session:
            for spec in sessions:
                _require_non_empty(spec.session_id, "session_id")
                for ct in spec.content_types:
                    _validate_content_type(ct)
                    _upsert_drip_row(
                        session,
                        course_slug=course_slug,
                        session_id=spec.session_id,
                        content_type=ct,
                        is_visible=predicate(ct),
                        updated_at=now,
                    )
            session.commit()
            return _fetch_matrix(session, course_slug)

    def unlock_all(
        self, course_slug: str, sessions: Sequence[SessionDripSpec]
    ) -> dict[str, dict[str, bool]]:
        """Set all configured Session Content Types visible for ``course_slug``."""
        return self._apply_preset(course_slug, sessions, lambda _ct: True)

    def lock_all(
        self, course_slug: str, sessions: Sequence[SessionDripSpec]
    ) -> dict[str, dict[str, bool]]:
        """Hide all configured Session Content Types for ``course_slug``."""
        return self._apply_preset(course_slug, sessions, lambda _ct: False)

    def set_exam_mode(
        self, course_slug: str, sessions: Sequence[SessionDripSpec]
    ) -> dict[str, dict[str, bool]]:
        """Enable Exam Mode: unlock only ``quiz`` items and hide all other content types."""
        return self._apply_preset(course_slug, sessions, lambda ct: ct == "quiz")

    def get_summary(
        self, course_slug: str, sessions: Sequence[SessionDripSpec]
    ) -> DripSummary:
        """Compute Drip Content unlock counts and percentages for ``course_slug``."""
        matrix = self.get_matrix(course_slug)
        total = 0
        unlocked = 0
        by_type: dict[str, dict[str, int]] = {}

        for spec in sessions:
            _require_non_empty(spec.session_id, "session_id")
            session_map = matrix.get(spec.session_id, {})
            for ct in spec.content_types:
                _validate_content_type(ct)
                total += 1
                entry = by_type.setdefault(ct, {"total": 0, "unlocked": 0})
                entry["total"] += 1
                if session_map.get(ct, False):
                    unlocked += 1
                    entry["unlocked"] += 1

        percentage = round((unlocked / total) * 100.0, 2) if total > 0 else 0.0
        return DripSummary(
            total=total,
            unlocked=unlocked,
            percentage=percentage,
            by_type=by_type,
        )

    def export_json(self, course_slug: str) -> dict[str, Any]:
        """Export the Drip Content matrix for ``course_slug`` as a JSON-serializable dict."""
        _require_non_empty(course_slug, "course_slug")
        return {
            "course_slug": course_slug,
            "matrix": self.get_matrix(course_slug),
        }

    def import_json(
        self, course_slug: str, payload: Mapping[str, Any]
    ) -> dict[str, dict[str, bool]]:
        """Import a Drip Content matrix into ``course_slug``.

        Accepts either ``{"matrix": {session_id: {content_type: bool}}}`` (ignoring
        any foreign ``course_slug`` key) or a raw ``{session_id: {content_type: bool}}``
        mapping. Validates the entire payload before writing.
        """
        _require_non_empty(course_slug, "course_slug")
        if "matrix" in payload:
            raw_matrix = payload["matrix"]
            if not isinstance(raw_matrix, Mapping):
                raise ValueError("Payload 'matrix' field must be a mapping.")
        else:
            raw_matrix = payload

        validated: list[tuple[str, str, bool]] = []
        for session_id, content_map in raw_matrix.items():
            if not isinstance(session_id, str) or not session_id.strip():
                raise ValueError(f"Invalid session_id {session_id!r}; expected non-empty string.")
            if not isinstance(content_map, Mapping):
                raise ValueError(  # noqa: TRY004
                    f"Entry for session {session_id!r} must be a mapping of content types to booleans."
                )
            for content_type, is_visible in content_map.items():
                if not isinstance(content_type, str):
                    raise ValueError(  # noqa: TRY004
                        f"Invalid content_type {content_type!r}; expected string."
                    )
                _validate_content_type(content_type)
                if not isinstance(is_visible, bool):
                    raise ValueError(  # noqa: TRY004
                        f"Visibility for ({session_id!r}, {content_type!r}) must be a bool, "
                        f"got {type(is_visible).__name__}."
                    )
                validated.append((session_id, content_type, is_visible))

        now = datetime.now(UTC)
        with self._session_factory() as session:
            for session_id, content_type, is_visible in validated:
                _upsert_drip_row(
                    session,
                    course_slug=course_slug,
                    session_id=session_id,
                    content_type=content_type,
                    is_visible=is_visible,
                    updated_at=now,
                )
            session.commit()
            return _fetch_matrix(session, course_slug)
