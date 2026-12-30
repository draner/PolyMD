"""Tests for Normalized Student Key, QuizRepository, and DripRepository (ticket #13)."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from polymd.db import (
    DripRepository,
    DripSummary,
    DuplicateSubmissionError,
    QuizRepository,
    QuizStats,
    QuizSubmissionRecord,
    SessionDripSpec,
    create_db_engine,
    create_session_factory,
    normalize_student_key,
    run_migrations,
)


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    db_file = tmp_path / "polymd_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    run_migrations(db_url, "head")
    engine = create_db_engine(db_url)
    try:
        yield create_session_factory(engine)
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("raw_name", "expected"),
    [
        ("Élodie Martin", "elodie martin"),
        ("Martin elodie", "elodie martin"),
        ("ELODIE-MARTIN", "elodie martin"),
        ("  éLoDiE   mArTiN  ", "elodie martin"),
        ("Jean-François O'Brien", "brien francois jean o"),
        ("Anaïs  D'Artagnan!", "anais artagnan d"),
        ("Alice, Bob (2)", "2 alice bob"),
        ("", ""),
        ("   ---   ", ""),
        ("Renée-Claire", "claire renee"),
    ],
)
def test_normalize_student_key_canonicalizes_variants(raw_name: str, expected: str) -> None:
    assert normalize_student_key(raw_name) == expected


def test_quiz_repository_single_attempt_and_course_isolation(
    session_factory: sessionmaker[Session],
) -> None:
    repo = QuizRepository(session_factory)
    ts1 = datetime(2026, 12, 30, 9, 0, 0, tzinfo=UTC)
    ts2 = datetime(2026, 12, 30, 10, 0, 0, tzinfo=UTC)

    assert not repo.has_submitted("python-101", "final-exam", "elodie martin")
    assert repo.list_submissions("python-101") == []

    first = repo.create_submission(
        course_slug="python-101",
        student_name="Élodie Martin",
        quiz_id="final-exam",
        score=17.0,
        total=20.0,
        percentage=85.0,
        answers_json={"selected": {"1": "B"}, "correct": {"1": True}},
        is_single_attempt=True,
        ip_address="203.0.113.10",
        submitted_at=ts1,
    )
    assert isinstance(first, QuizSubmissionRecord)
    assert first.student_key == "elodie martin"
    assert first.is_single_attempt is True
    assert first.submitted_at == ts1
    assert first.submitted_at.tzinfo == UTC
    assert repo.has_submitted("python-101", "final-exam", "elodie martin")
    assert not repo.has_submitted("data-202", "final-exam", "elodie martin")

    # Reordered/accented/cased variant of the same student collides on single-attempt exam.
    with pytest.raises(DuplicateSubmissionError):
        repo.create_submission(
            course_slug="python-101",
            student_name="MARTIN, elodie",
            quiz_id="final-exam",
            score=20.0,
            total=20.0,
            percentage=100.0,
            answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
            is_single_attempt=True,
        )

    # Same student CAN take the single-attempt final exam in a different Course.
    other_course = repo.create_submission(
        course_slug="data-202",
        student_name="Martin Elodie",
        quiz_id="final-exam",
        score=14.0,
        total=20.0,
        percentage=70.0,
        answers_json={"selected": {"1": "C"}, "correct": {"1": False}},
        is_single_attempt=True,
        submitted_at=ts2,
    )
    assert other_course.course_slug == "data-202"

    # Same student CAN submit multiple attempts when is_single_attempt=False.
    a1 = repo.create_submission(
        course_slug="python-101",
        student_name="Élodie Martin",
        quiz_id="session-01",
        score=1.0,
        total=2.0,
        percentage=50.0,
        answers_json={"selected": {"1": "A", "2": "B"}, "correct": {"1": True, "2": False}},
        is_single_attempt=False,
        submitted_at=ts1,
    )
    a2 = repo.create_submission(
        course_slug="python-101",
        student_name="ELODIE-MARTIN",
        quiz_id="session-01",
        score=2.0,
        total=2.0,
        percentage=100.0,
        answers_json={"selected": {"1": "A", "2": "C"}, "correct": {"1": True, "2": True}},
        is_single_attempt=False,
        submitted_at=ts2,
    )
    assert a1.id != a2.id

    py_all = repo.list_submissions("python-101")
    assert [r.id for r in py_all] == [a2.id, a1.id, first.id]
    assert [r.id for r in repo.list_submissions("python-101", quiz_id="session-01")] == [
        a2.id,
        a1.id,
    ]
    assert [r.id for r in repo.list_submissions("data-202")] == [other_course.id]


def test_quiz_repository_stats_and_csv_export_empty_and_populated(
    session_factory: sessionmaker[Session],
) -> None:
    repo = QuizRepository(session_factory)

    # Empty stats and CSV export
    empty_stats = repo.get_stats("python-101")
    assert empty_stats == QuizStats(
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

    expected_header = [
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
    ]
    empty_csv = repo.export_csv("python-101")
    empty_rows = list(csv.reader(io.StringIO(empty_csv, newline="")))
    assert empty_rows == [expected_header]

    # Populated data across two courses and two quizzes
    repo.create_submission(
        course_slug="python-101",
        student_name='Élodie, "Martin"',
        quiz_id="s01",
        score=2.0,
        total=2.0,
        percentage=100.0,
        answers_json={"selected": {"1": "A", "2": "B"}, "correct": {"1": True, "2": True}},
        ip_address="198.51.100.1",
        submitted_at=datetime(2026, 12, 30, 8, 0, 0, tzinfo=UTC),
    )
    repo.create_submission(
        course_slug="python-101",
        student_name="Martin Elodie",
        quiz_id="s01",
        score=1.0,
        total=2.0,
        percentage=50.0,
        answers_json={"selected": {"1": "A", "2": "C"}, "correct": {"1": True, "2": False}},
        ip_address=None,
        submitted_at=datetime(2026, 12, 30, 9, 0, 0, tzinfo=UTC),
    )
    repo.create_submission(
        course_slug="python-101",
        student_name="François O'Brien",
        quiz_id="s01",
        score=0.0,
        total=2.0,
        percentage=0.0,
        answers_json={"selected": {"1": "D", "2": "D"}, "correct": {"1": False, "2": False}},
        ip_address="198.51.100.2",
        submitted_at=datetime(2026, 12, 30, 10, 0, 0, tzinfo=UTC),
    )
    # Different quiz in same course (excluded when filtering quiz_id="s01")
    repo.create_submission(
        course_slug="python-101",
        student_name="Chloé Bernard",
        quiz_id="s02",
        score=10.0,
        total=10.0,
        percentage=100.0,
        answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
    )
    # Different course (must never leak into python-101 stats or CSV)
    repo.create_submission(
        course_slug="data-202",
        student_name="Unrelated Student",
        quiz_id="s01",
        score=99.0,
        total=100.0,
        percentage=99.0,
        answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
    )

    stats = repo.get_stats("python-101", quiz_id="s01")
    assert stats.attempt_count == 3
    assert stats.distinct_students == 2
    assert stats.avg_score == 1.0
    assert stats.min_score == 0.0
    assert stats.max_score == 2.0
    assert stats.avg_percentage == 50.0
    assert stats.min_percentage == 0.0
    assert stats.max_percentage == 100.0
    assert stats.per_question_accuracy == {"1": 66.67, "2": 33.33}

    # Unfiltered course stats includes s01 + s02, still excludes data-202.
    all_py_stats = repo.get_stats("python-101")
    assert all_py_stats.attempt_count == 4
    assert all_py_stats.distinct_students == 3
    assert all_py_stats.max_score == 10.0

    # CSV round-trip preserves quotes, commas, Unicode names, and answers JSON.
    csv_text = repo.export_csv("python-101", quiz_id="s01")
    assert "\r\n" in csv_text
    rows = list(csv.DictReader(io.StringIO(csv_text, newline="")))
    assert len(rows) == 3
    assert all(r["course_slug"] == "python-101" and r["quiz_id"] == "s01" for r in rows)
    names = {r["student_name"] for r in rows}
    assert 'Élodie, "Martin"' in names
    assert "François O'Brien" in names
    elodie_row = next(r for r in rows if r["student_name"] == 'Élodie, "Martin"')
    assert elodie_row["student_key"] == "elodie martin"
    assert elodie_row["is_single_attempt"] == "false"
    assert elodie_row["ip_address"] == "198.51.100.1"
    assert json.loads(elodie_row["answers_json"]) == {
        "selected": {"1": "A", "2": "B"},
        "correct": {"1": True, "2": True},
    }
    martin_row = next(r for r in rows if r["student_name"] == "Martin Elodie")
    assert martin_row["ip_address"] == ""


def test_drip_repository_defaults_idempotency_presets_and_summary(
    session_factory: sessionmaker[Session],
) -> None:
    repo = DripRepository(session_factory)
    sessions = [
        SessionDripSpec("s01", ("lesson", "slides", "lab", "quiz", "solution")),
        SessionDripSpec("s02", ("lesson", "quiz", "solution")),
    ]

    assert repo.get_matrix("course-a") == {}

    # first_session_open=True opens first session except solution; s02 stays locked.
    matrix_a = repo.initialize_defaults(
        "course-a", sessions, first_session_open=True, unlock_all=False
    )
    assert matrix_a == {
        "s01": {
            "lesson": True,
            "slides": True,
            "lab": True,
            "quiz": True,
            "solution": False,
        },
        "s02": {
            "lesson": False,
            "quiz": False,
            "solution": False,
        },
    }

    # Toggle one item, then verify re-initialization is an idempotent no-op.
    assert repo.set_visibility("course-a", "s02", "lesson", True) is True
    after_reinit = repo.initialize_defaults(
        "course-a", sessions, first_session_open=False, unlock_all=True
    )
    assert after_reinit["s01"]["solution"] is False
    assert after_reinit["s02"]["lesson"] is True
    assert after_reinit["s02"]["quiz"] is False

    # course-b initialized with unlock_all=True remains isolated from course-a.
    matrix_b = repo.initialize_defaults(
        "course-b", sessions, first_session_open=False, unlock_all=True
    )
    assert all(all(v is True for v in cols.values()) for cols in matrix_b.values())
    assert repo.get_matrix("course-a")["s01"]["solution"] is False

    # course-c initialized with both flags False stays completely locked.
    matrix_c = repo.initialize_defaults(
        "course-c", sessions, first_session_open=False, unlock_all=False
    )
    assert all(all(v is False for v in cols.values()) for cols in matrix_c.values())

    # Exam Mode unlocks ONLY quiz items in course-a; course-b untouched.
    exam_a = repo.set_exam_mode("course-a", sessions)
    assert exam_a == {
        "s01": {
            "lesson": False,
            "slides": False,
            "lab": False,
            "quiz": True,
            "solution": False,
        },
        "s02": {
            "lesson": False,
            "quiz": True,
            "solution": False,
        },
    }
    summary_exam = repo.get_summary("course-a", sessions)
    assert summary_exam == DripSummary(
        total=8,
        unlocked=2,
        percentage=25.0,
        by_type={
            "lesson": {"total": 2, "unlocked": 0},
            "slides": {"total": 1, "unlocked": 0},
            "lab": {"total": 1, "unlocked": 0},
            "quiz": {"total": 2, "unlocked": 2},
            "solution": {"total": 2, "unlocked": 0},
        },
    )
    assert repo.get_matrix("course-b")["s01"]["lesson"] is True

    # unlock_all and lock_all presets.
    unlocked_a = repo.unlock_all("course-a", sessions)
    assert all(all(v is True for v in cols.values()) for cols in unlocked_a.values())
    assert repo.get_summary("course-a", sessions).percentage == 100.0

    locked_a = repo.lock_all("course-a", sessions)
    assert all(all(v is False for v in cols.values()) for cols in locked_a.values())
    assert repo.get_summary("course-a", sessions).unlocked == 0
    assert repo.get_summary("course-a", []).percentage == 0.0

    with pytest.raises(ValueError):
        repo.set_visibility("course-a", "s01", "final_exam", True)  # type: ignore[arg-type]


def test_drip_repository_set_session_visibility_is_atomic_and_course_scoped(
    session_factory: sessionmaker[Session],
) -> None:
    repo = DripRepository(session_factory)
    sessions = [
        SessionDripSpec("s01", ("lesson", "slides", "quiz")),
        SessionDripSpec("s02", ("lesson", "solution")),
    ]
    repo.initialize_defaults("course-a", sessions, first_session_open=False, unlock_all=False)
    repo.initialize_defaults("course-b", sessions, first_session_open=False, unlock_all=False)

    # Publish all configured content types for s01 in course-a only.
    matrix_on = repo.set_session_visibility(
        "course-a", "s01", ("lesson", "slides", "quiz"), True
    )
    assert matrix_on["s01"] == {"lesson": True, "slides": True, "quiz": True}
    assert matrix_on["s02"] == {"lesson": False, "solution": False}
    assert repo.get_matrix("course-b")["s01"] == {
        "lesson": False,
        "slides": False,
        "quiz": False,
    }

    # Hide all configured content types for s01 in course-a.
    matrix_off = repo.set_session_visibility(
        "course-a", "s01", ("lesson", "slides", "quiz"), False
    )
    assert matrix_off["s01"] == {"lesson": False, "slides": False, "quiz": False}

    # Invalid content type fails atomically without mutating prior rows.
    with pytest.raises(ValueError):
        repo.set_session_visibility(
            "course-a",
            "s01",
            ("lesson", "final_exam"),  # type: ignore[arg-type]
            True,
        )
    assert repo.get_matrix("course-a")["s01"]["lesson"] is False

    # Empty course_slug or session_id rejected.
    with pytest.raises(ValueError):
        repo.set_session_visibility("  ", "s01", ("lesson",), True)
    with pytest.raises(ValueError):
        repo.set_session_visibility("course-a", "", ("lesson",), True)


def test_drip_repository_json_export_import_round_trip_and_isolation(
    session_factory: sessionmaker[Session],
) -> None:
    repo = DripRepository(session_factory)
    sessions = [
        SessionDripSpec("s01", ("lesson", "slides", "quiz")),
        SessionDripSpec("s02", ("lesson", "solution")),
    ]

    repo.initialize_defaults("course-src", sessions, first_session_open=True, unlock_all=False)
    repo.set_visibility("course-src", "s02", "solution", True)

    exported = repo.export_json("course-src")
    assert exported == {
        "course_slug": "course-src",
        "matrix": {
            "s01": {"lesson": True, "slides": True, "quiz": True},
            "s02": {"lesson": False, "solution": True},
        },
    }

    # Importing wrapped payload into course-dst ignores payload's foreign course_slug.
    imported = repo.import_json("course-dst", exported)
    assert imported == exported["matrix"]
    assert repo.get_matrix("course-dst") == exported["matrix"]

    # Mutating course-dst via raw matrix shape must not affect course-src.
    raw_update = {"s01": {"lesson": False, "slides": False}}
    updated_dst = repo.import_json("course-dst", raw_update)
    assert updated_dst["s01"] == {"lesson": False, "slides": False, "quiz": True}
    assert repo.get_matrix("course-src")["s01"]["lesson"] is True

    # Invalid payloads fail atomically without modifying existing state.
    with pytest.raises(ValueError):
        repo.import_json(
            "course-dst",
            {
                "s01": {"lesson": True},
                "s02": {"final_exam": True},
            },
        )
    with pytest.raises(ValueError):
        repo.import_json("course-dst", {"s01": {"lesson": 1}})
    with pytest.raises(ValueError):
        repo.import_json("course-dst", {"s01": "not-a-mapping"})
    assert repo.get_matrix("course-dst")["s01"]["lesson"] is False


def test_quiz_repository_delete_submission_is_course_scoped_and_unblocks_retry(
    session_factory: sessionmaker[Session],
) -> None:
    repo = QuizRepository(session_factory)
    sub_a = repo.create_submission(
        course_slug="course-a",
        student_name="Élodie Martin",
        quiz_id="final_exam",
        score=10.0,
        total=20.0,
        percentage=50.0,
        answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
        is_single_attempt=True,
    )
    sub_b = repo.create_submission(
        course_slug="course-b",
        student_name="Élodie Martin",
        quiz_id="final_exam",
        score=18.0,
        total=20.0,
        percentage=90.0,
        answers_json={"selected": {"1": "B"}, "correct": {"1": True}},
        is_single_attempt=True,
    )

    # Non-existent ID returns False.
    assert repo.delete_submission("course-a", 999_999) is False

    # Cross-course deletion attempt returns False and preserves course-b submission.
    assert repo.delete_submission("course-a", sub_b.id) is False
    assert [r.id for r in repo.list_submissions("course-b")] == [sub_b.id]

    # Empty course_slug raises ValueError.
    with pytest.raises(ValueError):
        repo.delete_submission("   ", sub_a.id)

    # Matching course_slug and ID deletes the row and unblocks single-attempt resubmission.
    assert repo.delete_submission("course-a", sub_a.id) is True
    assert repo.delete_submission("course-a", sub_a.id) is False
    assert repo.has_submitted("course-a", "final_exam", "elodie martin") is False

    retried = repo.create_submission(
        course_slug="course-a",
        student_name="Élodie Martin",
        quiz_id="final_exam",
        score=16.0,
        total=20.0,
        percentage=80.0,
        answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
        is_single_attempt=True,
    )
    assert retried.id != sub_a.id
    assert repo.has_submitted("course-a", "final_exam", "elodie martin") is True
