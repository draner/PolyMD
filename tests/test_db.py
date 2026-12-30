"""Tests for the PolyMD SQLAlchemy 2.x + Alembic persistence layer (ticket #12)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateIndex

from polymd.db import (
    CourseSyncStateRecord,
    DripState,
    QuizSubmission,
    SyncStateRepository,
    create_db_engine,
    create_session_factory,
    downgrade_migrations,
    run_migrations,
)


def test_create_db_engine_creates_sqlite_parent_dirs_and_sets_pragmas(tmp_path: Path) -> None:
    db_file = tmp_path / "nested" / "data" / "polymd.db"
    assert not db_file.parent.exists()

    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_db_engine(db_url)
    try:
        session_factory = create_session_factory(engine)
        with session_factory() as session:
            fk_mode = session.execute(text("PRAGMA foreign_keys")).scalar_one()
            journal_mode = session.execute(text("PRAGMA journal_mode")).scalar_one()

        assert db_file.exists()
        assert fk_mode == 1
        assert str(journal_mode).lower() == "wal"
    finally:
        engine.dispose()


def test_migrations_upgrade_downgrade_upgrade_from_arbitrary_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other_cwd = tmp_path / "elsewhere"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    db_file = tmp_path / "migrations" / "polymd.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    run_migrations(db_url, "head")
    assert db_file.exists()

    engine = create_db_engine(db_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert {"quiz_submissions", "drip_states", "course_sync_states"}.issubset(tables)

        for table in ("quiz_submissions", "drip_states", "course_sync_states"):
            col_names = {col["name"] for col in inspect(engine).get_columns(table)}
            assert "course_slug" in col_names
    finally:
        engine.dispose()

    downgrade_migrations(db_url, "base")

    engine = create_db_engine(db_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert not ({"quiz_submissions", "drip_states", "course_sync_states"} & tables)
    finally:
        engine.dispose()

    run_migrations(db_url, "head")

    engine = create_db_engine(db_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert {"quiz_submissions", "drip_states", "course_sync_states"}.issubset(tables)
    finally:
        engine.dispose()


def test_schema_constraints_and_postgres_sqlite_partial_index_ddl(tmp_path: Path) -> None:
    db_file = tmp_path / "constraints.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    run_migrations(db_url, "head")

    partial_idx = next(
        idx
        for idx in QuizSubmission.__table__.indexes
        if idx.name == "uq_quiz_submissions_single_attempt"
    )
    sqlite_ddl = str(CreateIndex(partial_idx).compile(dialect=sqlite.dialect()))
    pg_ddl = str(CreateIndex(partial_idx).compile(dialect=postgresql.dialect()))
    assert "WHERE is_single_attempt = 1" in sqlite_ddl
    assert "WHERE is_single_attempt = true" in pg_ddl

    engine = create_db_engine(db_url)
    try:
        session_factory = create_session_factory(engine)

        # Single-attempt uniqueness enforced per (course_slug, student_key, quiz_id).
        with session_factory() as session:
            session.add(
                QuizSubmission(
                    course_slug="python-101",
                    student_name="Alice Martin",
                    student_key="alice martin",
                    quiz_id="final-exam",
                    is_single_attempt=True,
                    score=18.0,
                    total=20.0,
                    percentage=90.0,
                    answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
                )
            )
            session.commit()

        with session_factory() as session:
            session.add(
                QuizSubmission(
                    course_slug="python-101",
                    student_name="Alice Martin",
                    student_key="alice martin",
                    quiz_id="final-exam",
                    is_single_attempt=True,
                    score=19.0,
                    total=20.0,
                    percentage=95.0,
                    answers_json={"selected": {"1": "B"}, "correct": {"1": True}},
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        # Different course_slug or non-single-attempt rows are permitted.
        with session_factory() as session:
            session.add_all(
                [
                    QuizSubmission(
                        course_slug="data-202",
                        student_name="Alice Martin",
                        student_key="alice martin",
                        quiz_id="final-exam",
                        is_single_attempt=True,
                        score=15.0,
                        total=20.0,
                        percentage=75.0,
                        answers_json={},
                    ),
                    QuizSubmission(
                        course_slug="python-101",
                        student_name="Alice Martin",
                        student_key="alice martin",
                        quiz_id="session-01",
                        is_single_attempt=False,
                        score=2.0,
                        total=5.0,
                        percentage=40.0,
                        answers_json={},
                    ),
                    QuizSubmission(
                        course_slug="python-101",
                        student_name="Alice Martin",
                        student_key="alice martin",
                        quiz_id="session-01",
                        is_single_attempt=False,
                        score=5.0,
                        total=5.0,
                        percentage=100.0,
                        answers_json={},
                    ),
                ]
            )
            session.commit()

        # DripState uniqueness enforced per (course_slug, session_id, content_type).
        with session_factory() as session:
            session.add(
                DripState(
                    course_slug="python-101",
                    session_id="s01",
                    content_type="lesson",
                    is_visible=True,
                )
            )
            session.commit()

        with session_factory() as session:
            session.add(
                DripState(
                    course_slug="python-101",
                    session_id="s01",
                    content_type="lesson",
                    is_visible=False,
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()


def test_sync_state_repository_upsert_get_list_and_isolation(tmp_path: Path) -> None:
    db_file = tmp_path / "sync.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    run_migrations(db_url, "head")

    engine = create_db_engine(db_url)
    try:
        repo = SyncStateRepository(create_session_factory(engine))

        assert repo.get_state("missing-course") is None
        assert repo.list_states() == []

        ts_initial = datetime(2026, 12, 30, 10, 0, 0, tzinfo=UTC)
        first = repo.upsert_state(
            "zeta-course",
            "git",
            "ok",
            commit_sha="aaa111",
            last_error=None,
            last_synced_at=ts_initial,
        )
        assert isinstance(first, CourseSyncStateRecord)
        assert first.course_slug == "zeta-course"
        assert first.source_type == "git"
        assert first.status == "ok"
        assert first.commit_sha == "aaa111"
        assert first.last_error is None
        assert first.last_synced_at == ts_initial
        assert first.last_synced_at.tzinfo == UTC

        repo.upsert_state(
            "alpha-local",
            "local",
            "local",
            commit_sha=None,
            last_error=None,
        )

        # Updating zeta-course must not touch alpha-local.
        ts_error = datetime(2026, 12, 30, 11, 0, 0, tzinfo=UTC)
        updated_err = repo.upsert_state(
            "zeta-course",
            "git",
            "error",
            commit_sha="aaa111",
            last_error="network timeout",
            last_synced_at=ts_error,
        )
        assert updated_err.status == "error"
        assert updated_err.commit_sha == "aaa111"
        assert updated_err.last_error == "network timeout"
        assert updated_err.last_synced_at == ts_error

        local_state = repo.get_state("alpha-local")
        assert local_state is not None
        assert local_state.source_type == "local"
        assert local_state.status == "local"
        assert local_state.commit_sha is None
        assert local_state.last_error is None
        assert local_state.last_synced_at.tzinfo == UTC

        # Recovery clears last_error and advances commit_sha.
        recovered = repo.upsert_state(
            "zeta-course",
            "git",
            "ok",
            commit_sha="bbb222",
            last_error=None,
        )
        assert recovered.status == "ok"
        assert recovered.commit_sha == "bbb222"
        assert recovered.last_error is None

        all_states = repo.list_states()
        assert [s.course_slug for s in all_states] == ["alpha-local", "zeta-course"]
        assert repo.get_state("zeta-course") == recovered

        with pytest.raises(ValueError):
            repo.upsert_state("bad", "svn", "ok")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            repo.upsert_state("bad", "git", "pending")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            repo.upsert_state("   ", "git", "ok")
    finally:
        engine.dispose()
