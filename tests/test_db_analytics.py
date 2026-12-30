"""Tests for Score Aggregation Policy, per-quiz analytics, and Gradebook (ticket #33)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from polymd.db import (
    DEFAULT_AGGREGATION_POLICY,
    CohortReportEntry,
    QuizRepository,
    QuizSpec,
    QuizSubmissionRecord,
    build_course_analytics,
    create_db_engine,
    create_session_factory,
    run_migrations,
    select_retained_submission,
    validate_aggregation_policy,
)


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    db_file = tmp_path / "polymd_analytics.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    run_migrations(db_url, "head")
    engine = create_db_engine(db_url)
    try:
        yield create_session_factory(engine)
    finally:
        engine.dispose()


def _make_record(
    *,
    record_id: int,
    course_slug: str = "cs101",
    student_name: str = "Alice Martin",
    student_key: str = "alice martin",
    quiz_id: str = "s1",
    score: float = 1.0,
    total: float = 2.0,
    percentage: float = 50.0,
    submitted_at: datetime | None = None,
    answers_json: dict[str, object] | None = None,
    is_single_attempt: bool = False,
) -> QuizSubmissionRecord:
    ts = submitted_at or datetime(2026, 12, 30, 10, 0, 0, tzinfo=UTC)
    return QuizSubmissionRecord(
        id=record_id,
        course_slug=course_slug,
        student_name=student_name,
        student_key=student_key,
        quiz_id=quiz_id,
        is_single_attempt=is_single_attempt,
        score=score,
        total=total,
        percentage=percentage,
        answers_json=answers_json if answers_json is not None else {"selected": {}, "correct": {}},
        ip_address=None,
        submitted_at=ts,
    )


def test_score_aggregation_policy_selection_and_tie_breaks() -> None:
    assert DEFAULT_AGGREGATION_POLICY == "best"
    assert validate_aggregation_policy("best") == "best"
    assert validate_aggregation_policy("latest") == "latest"
    assert validate_aggregation_policy("first") == "first"

    with pytest.raises(ValueError):
        validate_aggregation_policy("median")
    with pytest.raises(ValueError):
        select_retained_submission([], "best")

    t1 = datetime(2026, 12, 30, 9, 0, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 30, 10, 0, 0, tzinfo=UTC)
    t3 = datetime(2026, 12, 30, 11, 0, 0, tzinfo=UTC)

    # Divergence across best / latest / first.
    first_attempt = _make_record(record_id=1, score=2.0, total=4.0, percentage=50.0, submitted_at=t1)
    best_attempt = _make_record(record_id=2, score=4.0, total=4.0, percentage=100.0, submitted_at=t2)
    latest_attempt = _make_record(record_id=3, score=3.0, total=4.0, percentage=75.0, submitted_at=t3)
    attempts = [latest_attempt, first_attempt, best_attempt]

    assert select_retained_submission(attempts, "best").id == 2
    assert select_retained_submission(attempts, "latest").id == 3
    assert select_retained_submission(attempts, "first").id == 1

    # best tie-break 1: same percentage -> higher score wins.
    low_score = _make_record(record_id=10, score=2.0, total=4.0, percentage=50.0, submitted_at=t3)
    high_score = _make_record(record_id=11, score=5.0, total=10.0, percentage=50.0, submitted_at=t1)
    assert select_retained_submission([low_score, high_score], "best").id == 11

    # best tie-break 2: same percentage and score -> most recent submitted_at wins.
    older = _make_record(record_id=20, score=4.0, total=4.0, percentage=100.0, submitted_at=t1)
    newer = _make_record(record_id=21, score=4.0, total=4.0, percentage=100.0, submitted_at=t2)
    assert select_retained_submission([older, newer], "best").id == 21

    # best tie-break 3: same percentage, score, and submitted_at -> highest id wins.
    same_ts_low_id = _make_record(record_id=30, score=4.0, total=4.0, percentage=100.0, submitted_at=t2)
    same_ts_high_id = _make_record(record_id=31, score=4.0, total=4.0, percentage=100.0, submitted_at=t2)
    assert select_retained_submission([same_ts_low_id, same_ts_high_id], "best").id == 31

    # latest tie-break: same submitted_at -> highest id; first tie-break -> lowest id.
    assert select_retained_submission([same_ts_low_id, same_ts_high_id], "latest").id == 31
    assert select_retained_submission([same_ts_low_id, same_ts_high_id], "first").id == 30


def test_per_quiz_analytics_distribution_policy_and_question_isolation(
    session_factory: sessionmaker[Session],
) -> None:
    repo = QuizRepository(session_factory)
    t1 = datetime(2026, 12, 30, 8, 0, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 30, 9, 0, 0, tzinfo=UTC)

    # Alice submits s1 twice: first 25% (1/4), then 100% (4/4).
    repo.create_submission(
        course_slug="cs101",
        student_name="Alice Martin",
        quiz_id="s1",
        score=1.0,
        total=4.0,
        percentage=25.0,
        answers_json={
            "selected": {"1": "A", "2": "B", "10": "C"},  # Q10 unanswered? No, Q10=C
            "correct": {"1": True, "2": False, "10": False},
        },
        submitted_at=t1,
    )
    repo.create_submission(
        course_slug="cs101",
        student_name="alice-martin",
        quiz_id="s1",
        score=4.0,
        total=4.0,
        percentage=100.0,
        answers_json={
            "selected": {"1": "A", "2": "A", "10": "A"},
            "correct": {"1": True, "2": True, "10": True},
        },
        submitted_at=t2,
    )
    # Bob submits s1 once: 75% (3/4), Q10 unanswered (omitted from selected, False in correct).
    repo.create_submission(
        course_slug="cs101",
        student_name="Bob Dupont",
        quiz_id="s1",
        score=3.0,
        total=4.0,
        percentage=75.0,
        answers_json={
            "selected": {"1": "A", "2": "B"},
            "correct": {"1": True, "2": True, "10": False},
        },
        submitted_at=t1,
    )
    # Carol submits s1 once: 50% (2/4).
    repo.create_submission(
        course_slug="cs101",
        student_name="Carol Bernard",
        quiz_id="s1",
        score=2.0,
        total=4.0,
        percentage=50.0,
        answers_json={
            "selected": {"1": "B", "2": "C", "10": "D"},
            "correct": {"1": False, "2": False, "10": False},
        },
        submitted_at=t1,
    )
    # Dave submits s1 once: 49.99% (just below pass threshold / in 0_49 bucket).
    repo.create_submission(
        course_slug="cs101",
        student_name="Dave Durand",
        quiz_id="s1",
        score=2.0,
        total=4.0,
        percentage=49.99,
        answers_json={
            "selected": {"1": "C", "2": "d", "10": "A"},
            "correct": {"1": False, "2": False, "10": True},
        },
        submitted_at=t1,
    )
    # Distinct quiz s2 has its own question "1" — must NEVER collide with s1 question "1".
    repo.create_submission(
        course_slug="cs101",
        student_name="Alice Martin",
        quiz_id="s2",
        score=0.0,
        total=1.0,
        percentage=0.0,
        answers_json={"selected": {"1": "D"}, "correct": {"1": False}},
        submitted_at=t1,
    )

    configured = [
        QuizSpec(quiz_id="s1", title="Session 1 Quiz"),
        QuizSpec(quiz_id="s2", title="Session 2 Quiz"),
        QuizSpec(quiz_id="final_exam", title="Final Exam"),
    ]
    subs = repo.list_submissions("cs101")

    analytics_best = build_course_analytics("cs101", subs, configured, policy="best")
    assert [q.quiz_id for q in analytics_best.quizzes] == ["s1", "s2", "final_exam"]

    s1 = analytics_best.quizzes[0]
    assert s1.archived is False
    assert s1.attempt_count == 5
    assert s1.distinct_students == 4
    # Retained scores under best: Alice 100 (4), Bob 75 (3), Carol 50 (2), Dave 49.99 (2)
    assert s1.avg_score == 2.75
    assert s1.avg_percentage == 68.75
    assert s1.median_percentage == 62.5
    assert s1.min_percentage == 49.99
    assert s1.max_percentage == 100.0
    assert s1.pass_rate == 75.0
    assert s1.distribution == {"0_49": 1, "50_74": 1, "75_89": 1, "90_100": 1}

    # Numeric question ordering: "1", "2", "10" (not "1", "10", "2").
    assert [q.question_number for q in s1.per_question] == ["1", "2", "10"]
    q1, q2, q10 = s1.per_question
    assert (q1.total, q1.correct, q1.accuracy, q1.unanswered) == (4, 2, 50.0, 0)
    assert q1.options == {"A": 2, "B": 1, "C": 1}
    assert q2.options == {"A": 1, "B": 1, "C": 1, "D": 1}  # lowercase "d" normalized
    assert (q10.total, q10.correct, q10.accuracy, q10.unanswered) == (4, 2, 50.0, 1)
    assert q10.options == {"A": 2, "D": 1}

    # s2 question "1" is completely isolated from s1 question "1".
    s2 = analytics_best.quizzes[1]
    assert len(s2.per_question) == 1
    assert s2.per_question[0].accuracy == 0.0
    assert s2.per_question[0].options == {"D": 1}

    # Empty configured quiz still appears with zeroed metrics.
    final = analytics_best.quizzes[2]
    assert final.attempt_count == 0
    assert final.distinct_students == 0
    assert final.avg_percentage == 0.0
    assert final.median_percentage == 0.0
    assert final.pass_rate == 0.0
    assert final.distribution == {"0_49": 0, "50_74": 0, "75_89": 0, "90_100": 0}
    assert final.per_question == ()

    # Under "first", Alice's 25% attempt is retained instead of 100%.
    analytics_first = build_course_analytics("cs101", subs, configured, policy="first")
    s1_first = analytics_first.quizzes[0]
    assert s1_first.attempt_count == 5
    assert s1_first.distinct_students == 4
    # Retained: Alice 25, Bob 75, Carol 50, Dave 49.99 -> mean 49.9975 -> 50.0, pass_rate 50.0
    assert s1_first.avg_percentage == 50.0
    assert s1_first.median_percentage == 50.0
    assert s1_first.min_percentage == 25.0
    assert s1_first.max_percentage == 75.0
    assert s1_first.pass_rate == 50.0
    assert s1_first.distribution == {"0_49": 2, "50_74": 1, "75_89": 1, "90_100": 0}


def test_gradebook_matrix_archived_quizzes_and_submissions_list(
    session_factory: sessionmaker[Session],
) -> None:
    repo = QuizRepository(session_factory)
    t1 = datetime(2026, 12, 30, 8, 0, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 30, 9, 0, 0, tzinfo=UTC)
    t3 = datetime(2026, 12, 30, 10, 0, 0, tzinfo=UTC)

    # Alice: s1 twice (40% then 80%), final_exam 100%, archived quiz "old_s0" 100%.
    repo.create_submission(
        course_slug="cs101",
        student_name="alice martin",
        quiz_id="s1",
        score=2.0,
        total=5.0,
        percentage=40.0,
        answers_json={"selected": {"1": "B"}, "correct": {"1": False}},
        submitted_at=t1,
    )
    a_s1_best = repo.create_submission(
        course_slug="cs101",
        student_name="Alice Martin",
        quiz_id="s1",
        score=4.0,
        total=5.0,
        percentage=80.0,
        answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
        submitted_at=t2,
    )
    repo.create_submission(
        course_slug="cs101",
        student_name="Alice Martin",
        quiz_id="final_exam",
        score=10.0,
        total=10.0,
        percentage=100.0,
        answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
        is_single_attempt=True,
        submitted_at=t3,
    )
    repo.create_submission(
        course_slug="cs101",
        student_name="Alice Martin",
        quiz_id="old_s0",
        score=5.0,
        total=5.0,
        percentage=100.0,
        answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
        submitted_at=t1,
    )

    # Bob: attempted ONLY s1 (60%); missing final_exam.
    repo.create_submission(
        course_slug="cs101",
        student_name="Bob Dupont",
        quiz_id="s1",
        score=3.0,
        total=5.0,
        percentage=60.0,
        answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
        submitted_at=t2,
    )

    # Chloé: attempted ONLY archived quiz "old_s0" (80%).
    repo.create_submission(
        course_slug="cs101",
        student_name="Chloé Bernard",
        quiz_id="old_s0",
        score=4.0,
        total=5.0,
        percentage=80.0,
        answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
        submitted_at=t2,
    )

    configured = [
        QuizSpec(quiz_id="s1", title="Intro Quiz"),
        QuizSpec(quiz_id="final_exam", title="Final Exam"),
    ]
    subs = repo.list_submissions("cs101")
    analytics = build_course_analytics("cs101", subs, configured, policy="best")

    assert analytics.total_active_quizzes == 2
    assert analytics.archived_quiz_count == 1
    assert analytics.total_submissions == 6
    assert analytics.distinct_students == 3
    assert [(c.quiz_id, c.title, c.archived) for c in analytics.gradebook_columns] == [
        ("s1", "Intro Quiz", False),
        ("final_exam", "Final Exam", False),
        ("old_s0", "old_s0", True),
    ]

    rows_by_key = {row.student_key: row for row in analytics.gradebook_rows}
    assert list(rows_by_key.keys()) == ["alice martin", "bernard chloe", "bob dupont"]

    alice = rows_by_key["alice martin"]
    assert alice.student_name == "Alice Martin"  # from latest submission
    assert alice.completed == 2
    assert alice.total_active == 2
    assert alice.avg_attempted_pct == 90.0  # (80 + 100) / 2; archived excluded
    assert alice.avg_all_pct == 90.0
    assert alice.scores["s1"] is not None
    assert alice.scores["s1"].submission_id == a_s1_best.id
    assert alice.scores["s1"].attempt_count == 2
    assert alice.scores["old_s0"] is not None
    assert alice.scores["old_s0"].percentage == 100.0

    bob = rows_by_key["bob dupont"]
    assert bob.completed == 1
    assert bob.total_active == 2
    assert bob.avg_attempted_pct == 60.0
    assert bob.avg_all_pct == 30.0  # (60 + 0) / 2
    assert bob.scores["final_exam"] is None
    assert bob.scores["old_s0"] is None

    chloe = rows_by_key["bernard chloe"]
    assert chloe.completed == 0
    assert chloe.total_active == 2
    assert chloe.avg_attempted_pct is None
    assert chloe.avg_all_pct == 0.0
    assert chloe.scores["old_s0"] is not None
    assert chloe.scores["old_s0"].percentage == 80.0

    # Under "first", Alice's s1 drops from 80% to 40%, so average becomes (40 + 100)/2 = 70%.
    analytics_first = build_course_analytics("cs101", subs, configured, policy="first")
    alice_first = next(r for r in analytics_first.gradebook_rows if r.student_key == "alice martin")
    assert alice_first.avg_attempted_pct == 70.0
    assert alice_first.avg_all_pct == 70.0

    # Submissions list is newest first and flags archived quiz + quiz_title.
    assert len(analytics.submissions) == 6
    assert analytics.submissions[0].quiz_id == "final_exam"
    assert analytics.submissions[0].quiz_title == "Final Exam"
    assert analytics.submissions[0].archived is False
    assert analytics.submissions[0].is_single_attempt is True
    archived_items = [item for item in analytics.submissions if item.quiz_id == "old_s0"]
    assert len(archived_items) == 2
    assert all(item.archived is True and item.quiz_title == "old_s0" for item in archived_items)

    # Foreign course_slug submission raises ValueError loudly.
    foreign = _make_record(record_id=999, course_slug="other-course")
    with pytest.raises(ValueError, match="other-course"):
        build_course_analytics("cs101", [*subs, foreign], configured)


def test_cohort_report_matching_and_json_serialization(
    session_factory: sessionmaker[Session],
) -> None:
    repo = QuizRepository(session_factory)
    ts = datetime(2026, 12, 30, 12, 0, 0, tzinfo=UTC)

    sub_elodie = repo.create_submission(
        course_slug="cs101",
        student_name="Élodie Martin",
        quiz_id="s1",
        score=4.0,
        total=5.0,
        percentage=80.0,
        answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
        submitted_at=ts,
    )
    repo.create_submission(
        course_slug="cs101",
        student_name="Bob Dupont",
        quiz_id="s1",
        score=2.0,
        total=5.0,
        percentage=40.0,
        answers_json={"selected": {"1": "B"}, "correct": {"1": False}},
        submitted_at=ts,
    )

    reports = [
        CohortReportEntry(
            report_id="team-01",
            team_name="Team Alpha",
            # Reordered, uppercase, accent-stripped, hyphenated variant + report-only member.
            members=("MARTIN, elodie", "Zoe Unsubmitted"),
            final_score=18.5,
        ),
    ]
    configured = [QuizSpec(quiz_id="s1", title="Session 1")]
    subs = repo.list_submissions("cs101")
    analytics = build_course_analytics(
        "cs101",
        subs,
        configured,
        policy="best",
        cohort_reports=reports,
    )

    # No phantom row for "Zoe Unsubmitted".
    assert [r.student_key for r in analytics.gradebook_rows] == ["bob dupont", "elodie martin"]

    rows = {r.student_key: r for r in analytics.gradebook_rows}
    elodie = rows["elodie martin"]
    assert elodie.cohort_report_score == 18.5
    assert elodie.cohort_report_id == "team-01"
    assert elodie.cohort_team_name == "Team Alpha"
    # Cohort Report score is NEVER merged into quiz averages.
    assert elodie.avg_attempted_pct == 80.0
    assert elodie.avg_all_pct == 80.0

    bob = rows["bob dupont"]
    assert bob.cohort_report_score is None
    assert bob.cohort_report_id is None
    assert bob.cohort_team_name is None

    # JSON serialization matches cross-ticket contract keys cleanly.
    payload = json.loads(json.dumps(analytics.to_dict()))
    assert payload["course_slug"] == "cs101"
    assert payload["policy"] == "best"
    assert payload["total_active_quizzes"] == 1
    assert payload["archived_quiz_count"] == 0
    assert payload["total_submissions"] == 2
    assert payload["distinct_students"] == 2
    assert payload["quizzes"][0]["quiz_id"] == "s1"
    assert payload["quizzes"][0]["per_question"] == [
        {
            "question_number": "1",
            "total": 2,
            "correct": 1,
            "accuracy": 50.0,
            "options": {"A": 1, "B": 1},
            "unanswered": 0,
        }
    ]
    elodie_payload = next(r for r in payload["gradebook"] if r["student_key"] == "elodie martin")
    assert elodie_payload["scores"]["s1"] == {
        "submission_id": sub_elodie.id,
        "score": 4.0,
        "total": 5.0,
        "percentage": 80.0,
        "submitted_at": ts.isoformat(),
        "attempt_count": 1,
    }
    assert elodie_payload["cohort_report_score"] == 18.5
    assert elodie_payload["cohort_report_id"] == "team-01"
    assert elodie_payload["cohort_team_name"] == "Team Alpha"
    assert payload["submissions"][0]["submitted_at"] == ts.isoformat()
    assert payload["submissions"][0]["quiz_title"] == "Session 1"
