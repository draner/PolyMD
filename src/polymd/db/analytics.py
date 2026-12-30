"""Privacy-preserving Gradebook, Score Aggregation Policy, and per-quiz analytics."""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast

from polymd.db.normalize import normalize_student_key
from polymd.db.repositories import (
    QuizSubmissionRecord,
    _ensure_utc,
    _question_sort_key,
    _require_non_empty,
)

ScoreAggregationPolicy = Literal["best", "latest", "first"]

VALID_AGGREGATION_POLICIES: tuple[ScoreAggregationPolicy, ...] = ("best", "latest", "first")
DEFAULT_AGGREGATION_POLICY: ScoreAggregationPolicy = "best"
_VALID_POLICY_SET: frozenset[str] = frozenset(VALID_AGGREGATION_POLICIES)
_EMPTY_DISTRIBUTION: dict[str, int] = {
    "0_49": 0,
    "50_74": 0,
    "75_89": 0,
    "90_100": 0,
}


@dataclass(frozen=True)
class QuizSpec:
    """Lightweight configured quiz declaration decoupling ``db`` from ``config``."""

    quiz_id: str
    title: str


@dataclass(frozen=True)
class CohortReportEntry:
    """Lightweight Cohort Report score projection decoupling ``db`` from ``markdown``."""

    report_id: str
    team_name: str
    members: tuple[str, ...]
    final_score: float


@dataclass(frozen=True)
class QuestionAnalytics:
    """Per-question accuracy and option/distractor breakdown for a single quiz."""

    question_number: str
    total: int
    correct: int
    accuracy: float
    options: dict[str, int]
    unanswered: int = 0


@dataclass(frozen=True)
class QuizAnalytics:
    """Aggregated analytics for a single quiz under a ``ScoreAggregationPolicy``."""

    quiz_id: str
    title: str
    archived: bool
    attempt_count: int
    distinct_students: int
    avg_score: float
    avg_percentage: float
    median_percentage: float
    min_percentage: float
    max_percentage: float
    pass_rate: float
    distribution: dict[str, int]
    per_question: tuple[QuestionAnalytics, ...]


@dataclass(frozen=True)
class GradebookQuizColumn:
    """Column metadata for a single quiz in the Gradebook matrix."""

    quiz_id: str
    title: str
    archived: bool


@dataclass(frozen=True)
class GradebookCell:
    """Retained submission cell for one ``(student_key, quiz_id)`` intersection."""

    submission_id: int
    score: float
    total: float
    percentage: float
    submitted_at: datetime
    attempt_count: int


@dataclass(frozen=True)
class GradebookRow:
    """Consolidated per-student Gradebook row scoped to a single Course."""

    student_name: str
    student_key: str
    scores: dict[str, GradebookCell | None]
    completed: int
    total_active: int
    avg_attempted_pct: float | None
    avg_all_pct: float
    cohort_report_score: float | None = None
    cohort_report_id: str | None = None
    cohort_team_name: str | None = None


@dataclass(frozen=True)
class SubmissionSummary:
    """Serializable summary entry for an individual Quiz Submission."""

    id: int
    student_name: str
    student_key: str
    quiz_id: str
    quiz_title: str
    archived: bool
    is_single_attempt: bool
    score: float
    total: float
    percentage: float
    submitted_at: datetime


@dataclass(frozen=True)
class CourseAnalytics:
    """Course-scoped analytics computed under a ``ScoreAggregationPolicy``."""

    course_slug: str
    policy: ScoreAggregationPolicy
    quizzes: tuple[QuizAnalytics, ...]
    gradebook_columns: tuple[GradebookQuizColumn, ...]
    gradebook_rows: tuple[GradebookRow, ...]
    submissions: tuple[SubmissionSummary, ...]
    total_active_quizzes: int
    archived_quiz_count: int
    total_submissions: int
    distinct_students: int

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of this analytics snapshot."""
        return {
            "course_slug": self.course_slug,
            "policy": self.policy,
            "total_active_quizzes": self.total_active_quizzes,
            "archived_quiz_count": self.archived_quiz_count,
            "total_submissions": self.total_submissions,
            "distinct_students": self.distinct_students,
            "quizzes": [
                {
                    "quiz_id": q.quiz_id,
                    "title": q.title,
                    "archived": q.archived,
                    "attempt_count": q.attempt_count,
                    "distinct_students": q.distinct_students,
                    "avg_score": q.avg_score,
                    "avg_percentage": q.avg_percentage,
                    "median_percentage": q.median_percentage,
                    "min_percentage": q.min_percentage,
                    "max_percentage": q.max_percentage,
                    "pass_rate": q.pass_rate,
                    "distribution": dict(q.distribution),
                    "per_question": [
                        {
                            "question_number": pq.question_number,
                            "total": pq.total,
                            "correct": pq.correct,
                            "accuracy": pq.accuracy,
                            "options": dict(pq.options),
                            "unanswered": pq.unanswered,
                        }
                        for pq in q.per_question
                    ],
                }
                for q in self.quizzes
            ],
            "gradebook_columns": [
                {
                    "quiz_id": col.quiz_id,
                    "title": col.title,
                    "archived": col.archived,
                }
                for col in self.gradebook_columns
            ],
            "gradebook": [
                {
                    "student_name": row.student_name,
                    "student_key": row.student_key,
                    "scores": {
                        qid: (
                            {
                                "submission_id": cell.submission_id,
                                "score": cell.score,
                                "total": cell.total,
                                "percentage": cell.percentage,
                                "submitted_at": cell.submitted_at.isoformat(),
                                "attempt_count": cell.attempt_count,
                            }
                            if cell is not None
                            else None
                        )
                        for qid, cell in row.scores.items()
                    },
                    "completed": row.completed,
                    "total_active": row.total_active,
                    "avg_attempted_pct": row.avg_attempted_pct,
                    "avg_all_pct": row.avg_all_pct,
                    "cohort_report_score": row.cohort_report_score,
                    "cohort_report_id": row.cohort_report_id,
                    "cohort_team_name": row.cohort_team_name,
                }
                for row in self.gradebook_rows
            ],
            "submissions": [
                {
                    "id": sub.id,
                    "student_name": sub.student_name,
                    "student_key": sub.student_key,
                    "quiz_id": sub.quiz_id,
                    "quiz_title": sub.quiz_title,
                    "archived": sub.archived,
                    "is_single_attempt": sub.is_single_attempt,
                    "score": sub.score,
                    "total": sub.total,
                    "percentage": sub.percentage,
                    "submitted_at": sub.submitted_at.isoformat(),
                }
                for sub in self.submissions
            ],
        }


def validate_aggregation_policy(policy: str) -> ScoreAggregationPolicy:
    """Validate and return a canonical ``ScoreAggregationPolicy``."""
    if policy not in _VALID_POLICY_SET:
        raise ValueError(
            f"Invalid aggregation policy {policy!r}; "
            f"expected one of {list(VALID_AGGREGATION_POLICIES)}."
        )
    return cast(ScoreAggregationPolicy, policy)


def select_retained_submission(
    submissions: Sequence[QuizSubmissionRecord],
    policy: ScoreAggregationPolicy = DEFAULT_AGGREGATION_POLICY,
) -> QuizSubmissionRecord:
    """Select the single retained submission for a student on a quiz under ``policy``.

    Tie-break rules:
    - ``best``: highest ``percentage``, then highest ``score``, then most recent
      ``submitted_at``, then highest ``id``.
    - ``latest``: most recent ``submitted_at``, then highest ``id``.
    - ``first``: earliest ``submitted_at``, then lowest ``id``.
    """
    validated_policy = validate_aggregation_policy(policy)
    if not submissions:
        raise ValueError("submissions must be non-empty.")

    if validated_policy == "best":
        return max(
            submissions,
            key=lambda r: (r.percentage, r.score, _ensure_utc(r.submitted_at), r.id),
        )
    if validated_policy == "latest":
        return max(
            submissions,
            key=lambda r: (_ensure_utc(r.submitted_at), r.id),
        )
    return min(
        submissions,
        key=lambda r: (_ensure_utc(r.submitted_at), r.id),
    )


def _distribution_bucket(percentage: float) -> str:
    if percentage < 50.0:
        return "0_49"
    if percentage < 75.0:
        return "50_74"
    if percentage < 90.0:
        return "75_89"
    return "90_100"


def _compute_per_question(
    retained: Sequence[QuizSubmissionRecord],
) -> tuple[QuestionAnalytics, ...]:
    totals: dict[str, int] = {}
    correct_counts: dict[str, int] = {}
    option_counts: dict[str, dict[str, int]] = {}
    unanswered_counts: dict[str, int] = {}

    for record in retained:
        raw_correct = record.answers_json.get("correct")
        raw_selected = record.answers_json.get("selected")
        correct_map = raw_correct if isinstance(raw_correct, dict) else {}
        selected_map = raw_selected if isinstance(raw_selected, dict) else {}

        for raw_key, is_correct in correct_map.items():
            q_key = str(raw_key)
            totals[q_key] = totals.get(q_key, 0) + 1
            if bool(is_correct):
                correct_counts[q_key] = correct_counts.get(q_key, 0) + 1

            raw_choice: Any = selected_map.get(raw_key)
            if raw_choice is None:
                raw_choice = selected_map.get(q_key)
            choice = str(raw_choice).strip().upper() if raw_choice is not None else ""
            if choice:
                per_q_opts = option_counts.setdefault(q_key, {})
                per_q_opts[choice] = per_q_opts.get(choice, 0) + 1
            else:
                unanswered_counts[q_key] = unanswered_counts.get(q_key, 0) + 1

    items: list[QuestionAnalytics] = []
    for q_key in sorted(totals, key=_question_sort_key):
        total = totals[q_key]
        correct = correct_counts.get(q_key, 0)
        opts = option_counts.get(q_key, {})
        items.append(
            QuestionAnalytics(
                question_number=q_key,
                total=total,
                correct=correct,
                accuracy=round((correct / total) * 100.0, 2) if total > 0 else 0.0,
                options={k: opts[k] for k in sorted(opts)},
                unanswered=unanswered_counts.get(q_key, 0),
            )
        )
    return tuple(items)


def _compute_quiz_analytics(
    *,
    quiz_id: str,
    title: str,
    archived: bool,
    attempts: Sequence[QuizSubmissionRecord],
    retained: Sequence[QuizSubmissionRecord],
) -> QuizAnalytics:
    if not retained:
        return QuizAnalytics(
            quiz_id=quiz_id,
            title=title,
            archived=archived,
            attempt_count=0,
            distinct_students=0,
            avg_score=0.0,
            avg_percentage=0.0,
            median_percentage=0.0,
            min_percentage=0.0,
            max_percentage=0.0,
            pass_rate=0.0,
            distribution=dict(_EMPTY_DISTRIBUTION),
            per_question=(),
        )

    scores = [r.score for r in retained]
    percentages = [r.percentage for r in retained]
    count = len(retained)
    distribution = dict(_EMPTY_DISTRIBUTION)
    passed = 0
    for pct in percentages:
        distribution[_distribution_bucket(pct)] += 1
        if pct >= 50.0:
            passed += 1

    return QuizAnalytics(
        quiz_id=quiz_id,
        title=title,
        archived=archived,
        attempt_count=len(attempts),
        distinct_students=count,
        avg_score=round(sum(scores) / count, 2),
        avg_percentage=round(sum(percentages) / count, 2),
        median_percentage=round(float(statistics.median(percentages)), 2),
        min_percentage=min(percentages),
        max_percentage=max(percentages),
        pass_rate=round((passed / count) * 100.0, 2),
        distribution=distribution,
        per_question=_compute_per_question(retained),
    )


def build_course_analytics(
    course_slug: str,
    submissions: Sequence[QuizSubmissionRecord],
    configured_quizzes: Sequence[QuizSpec] = (),
    *,
    policy: ScoreAggregationPolicy = DEFAULT_AGGREGATION_POLICY,
    cohort_reports: Sequence[CohortReportEntry] = (),
) -> CourseAnalytics:
    """Build per-quiz analytics, Gradebook rows, and submission summaries for ``course_slug``."""
    _require_non_empty(course_slug, "course_slug")
    validated_policy = validate_aggregation_policy(policy)

    for sub in submissions:
        if sub.course_slug != course_slug:
            raise ValueError(
                f"Submission {sub.id} belongs to course {sub.course_slug!r}, "
                f"expected {course_slug!r}."
            )

    active_order: list[QuizSpec] = []
    seen_active: set[str] = set()
    for spec in configured_quizzes:
        if spec.quiz_id not in seen_active:
            seen_active.add(spec.quiz_id)
            active_order.append(spec)

    by_quiz: dict[str, list[QuizSubmissionRecord]] = {}
    distinct_students: set[str] = set()
    for sub in submissions:
        by_quiz.setdefault(sub.quiz_id, []).append(sub)
        distinct_students.add(sub.student_key)

    archived_ids = sorted(qid for qid in by_quiz if qid not in seen_active)
    ordered_specs: list[tuple[str, str, bool]] = [
        (spec.quiz_id, spec.title, False) for spec in active_order
    ] + [(qid, qid, True) for qid in archived_ids]

    quiz_analytics: list[QuizAnalytics] = []
    columns: list[GradebookQuizColumn] = []
    title_by_quiz: dict[str, str] = {}
    retained_by_student: dict[str, dict[str, GradebookCell]] = {}
    display_name_by_student: dict[str, tuple[tuple[datetime, int], str]] = {}

    for sub in submissions:
        sort_key = (_ensure_utc(sub.submitted_at), sub.id)
        prev = display_name_by_student.get(sub.student_key)
        if prev is None or sort_key > prev[0]:
            display_name_by_student[sub.student_key] = (sort_key, sub.student_name)

    for quiz_id, title, archived in ordered_specs:
        title_by_quiz[quiz_id] = title
        columns.append(GradebookQuizColumn(quiz_id=quiz_id, title=title, archived=archived))

        attempts = by_quiz.get(quiz_id, [])
        by_student: dict[str, list[QuizSubmissionRecord]] = {}
        for attempt in attempts:
            by_student.setdefault(attempt.student_key, []).append(attempt)

        retained_records: list[QuizSubmissionRecord] = []
        for student_key, student_attempts in by_student.items():
            chosen = select_retained_submission(student_attempts, validated_policy)
            retained_records.append(chosen)
            retained_by_student.setdefault(student_key, {})[quiz_id] = GradebookCell(
                submission_id=chosen.id,
                score=chosen.score,
                total=chosen.total,
                percentage=chosen.percentage,
                submitted_at=_ensure_utc(chosen.submitted_at),
                attempt_count=len(student_attempts),
            )

        quiz_analytics.append(
            _compute_quiz_analytics(
                quiz_id=quiz_id,
                title=title,
                archived=archived,
                attempts=attempts,
                retained=retained_records,
            )
        )

    report_by_student: dict[str, CohortReportEntry] = {}
    for report in cohort_reports:
        for member in report.members:
            member_key = normalize_student_key(member)
            if member_key and member_key not in report_by_student:
                report_by_student[member_key] = report

    active_ids = [spec.quiz_id for spec in active_order]
    total_active = len(active_ids)

    gradebook_rows: list[GradebookRow] = []
    for student_key in sorted(distinct_students):
        cells = retained_by_student.get(student_key, {})
        scores_map: dict[str, GradebookCell | None] = {
            col.quiz_id: cells.get(col.quiz_id) for col in columns
        }
        active_percentages = [
            cells[qid].percentage for qid in active_ids if qid in cells
        ]
        completed = len(active_percentages)
        avg_attempted_pct = (
            round(sum(active_percentages) / completed, 2) if completed > 0 else None
        )
        avg_all_pct = (
            round(sum(active_percentages) / total_active, 2) if total_active > 0 else 0.0
        )
        matched_report = report_by_student.get(student_key)
        gradebook_rows.append(
            GradebookRow(
                student_name=display_name_by_student[student_key][1],
                student_key=student_key,
                scores=scores_map,
                completed=completed,
                total_active=total_active,
                avg_attempted_pct=avg_attempted_pct,
                avg_all_pct=avg_all_pct,
                cohort_report_score=(
                    matched_report.final_score if matched_report is not None else None
                ),
                cohort_report_id=(
                    matched_report.report_id if matched_report is not None else None
                ),
                cohort_team_name=(
                    matched_report.team_name if matched_report is not None else None
                ),
            )
        )

    sorted_submissions = sorted(
        submissions,
        key=lambda r: (_ensure_utc(r.submitted_at), r.id),
        reverse=True,
    )
    submission_summaries = tuple(
        SubmissionSummary(
            id=sub.id,
            student_name=sub.student_name,
            student_key=sub.student_key,
            quiz_id=sub.quiz_id,
            quiz_title=title_by_quiz[sub.quiz_id],
            archived=sub.quiz_id not in seen_active,
            is_single_attempt=sub.is_single_attempt,
            score=sub.score,
            total=sub.total,
            percentage=sub.percentage,
            submitted_at=_ensure_utc(sub.submitted_at),
        )
        for sub in sorted_submissions
    )

    return CourseAnalytics(
        course_slug=course_slug,
        policy=validated_policy,
        quizzes=tuple(quiz_analytics),
        gradebook_columns=tuple(columns),
        gradebook_rows=tuple(gradebook_rows),
        submissions=submission_summaries,
        total_active_quizzes=total_active,
        archived_quiz_count=len(archived_ids),
        total_submissions=len(submissions),
        distinct_students=len(distinct_students),
    )
