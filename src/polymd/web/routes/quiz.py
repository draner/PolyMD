"""Server-side quiz and final exam grading API routes."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from polymd.auth import validate_student_name
from polymd.config import CourseEntry, CourseManifest, PathTraversalError, resolve_safe_path
from polymd.db import DuplicateSubmissionError, normalize_student_key
from polymd.i18n import t
from polymd.markdown import MarkdownError, grade_quiz, parse_quiz
from polymd.web.deps import (
    ensure_course_drip_defaults,
    get_client_ip,
    get_course_permissions,
    get_state,
    require_course_and_manifest,
)

router = APIRouter()

FINAL_EXAM_QUIZ_ID = "final_exam"


class SessionQuizSubmitRequest(BaseModel):
    """Request payload for ``POST /api/c/{slug}/quiz/submit``."""

    model_config = ConfigDict(extra="ignore")

    session_id: str = Field(min_length=1)
    student_name: str
    answers: dict[str, str] = Field(default_factory=dict)


class FinalExamSubmitRequest(BaseModel):
    """Request payload for ``POST /api/c/{slug}/quiz/final/submit``."""

    model_config = ConfigDict(extra="ignore")

    student_name: str
    answers: dict[str, str] = Field(default_factory=dict)


def _grade_and_persist_quiz(
    request: Request,
    course: CourseEntry,
    manifest: CourseManifest,
    *,
    quiz_id: str,
    rel_path: str,
    raw_student_name: str,
    answers: Mapping[str, str],
) -> JSONResponse:
    state = get_state(request)
    lang = manifest.language
    client_ip = get_client_ip(request)
    rate_key = f"quiz:{course.slug}:{client_ip}"

    rate_result = state.quiz_limiter.check_and_record(rate_key)
    if not rate_result.allowed:
        return JSONResponse(
            status_code=429,
            content={
                "detail": t(
                    lang,
                    "quiz.rate_limit_error",
                    seconds=rate_result.retry_after_seconds,
                )
            },
            headers={"Retry-After": str(rate_result.retry_after_seconds)},
        )

    try:
        student_name = validate_student_name(raw_student_name)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=t(lang, "quiz.invalid_name_error"),
        ) from exc

    course_root = state.sync_service.resolve_course_root(course)
    try:
        safe_quiz_path = resolve_safe_path(course_root, rel_path, must_exist=True)
        quiz_doc = parse_quiz(safe_quiz_path, course_root=course_root, strict=False)
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=t(lang, "errors.message_403")) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=t(lang, "errors.message_404")) from exc
    except MarkdownError as exc:
        raise HTTPException(status_code=500, detail=t(lang, "errors.message_500")) from exc

    student_key = normalize_student_key(student_name)
    if quiz_doc.single_attempt and state.quiz_repo.has_submitted(
        course.slug,
        quiz_id,
        student_key,
    ):
        raise HTTPException(status_code=409, detail=t(lang, "quiz.duplicate_error"))

    normalized_answers: dict[int | str, str] = {k: v for k, v in answers.items()}
    grade = grade_quiz(quiz_doc, normalized_answers)
    answers_json: dict[str, Any] = {
        "selected": {
            str(item.number): item.selected_answer
            for item in grade.results
            if item.selected_answer is not None
        },
        "correct": {str(item.number): item.is_correct for item in grade.results},
    }

    try:
        record = state.quiz_repo.create_submission(
            course_slug=course.slug,
            student_name=student_name,
            student_key=student_key,
            quiz_id=quiz_id,
            score=grade.score,
            total=grade.total,
            percentage=grade.percentage,
            answers_json=answers_json,
            is_single_attempt=quiz_doc.single_attempt,
            ip_address=client_ip,
        )
    except DuplicateSubmissionError as exc:
        raise HTTPException(status_code=409, detail=t(lang, "quiz.duplicate_error")) from exc

    return JSONResponse(
        status_code=200,
        content={
            "submission_id": record.id,
            "quiz_id": quiz_id,
            "student_name": student_name,
            "score": grade.score,
            "total": grade.total,
            "percentage": grade.percentage,
            "raw_points": grade.raw_points,
            "results": [
                {
                    "number": item.number,
                    "title": item.title,
                    "selected_answer": item.selected_answer,
                    "correct_answer": item.correct_answer,
                    "is_correct": item.is_correct,
                    "is_bonus": item.is_bonus,
                    "explanation": item.explanation,
                }
                for item in grade.results
            ],
        },
    )


@router.post("/api/c/{slug}/quiz/submit")
async def submit_session_quiz(
    request: Request,
    slug: str,
    payload: SessionQuizSubmitRequest,
) -> JSONResponse:
    """Grade and persist a Session formative or summative quiz submission."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        raise HTTPException(status_code=401, detail=t(manifest.language, "errors.message_401"))

    session = manifest.get_session(payload.session_id)
    if session is None or session.quiz is None:
        raise HTTPException(status_code=404, detail=t(manifest.language, "errors.message_404"))

    matrix = ensure_course_drip_defaults(state, course.slug, manifest)
    is_visible = bool(matrix.get(session.id, {}).get("quiz", False))
    if not is_visible and not perms.can_bypass_drip:
        raise HTTPException(status_code=403, detail=t(manifest.language, "session.locked_body"))

    return _grade_and_persist_quiz(
        request,
        course,
        manifest,
        quiz_id=session.id,
        rel_path=session.quiz,
        raw_student_name=payload.student_name,
        answers=payload.answers,
    )


@router.post("/api/c/{slug}/quiz/final/submit")
async def submit_final_exam(
    request: Request,
    slug: str,
    payload: FinalExamSubmitRequest,
) -> JSONResponse:
    """Grade and persist a Course's ``assessments.final_exam`` submission."""
    state = get_state(request)
    course, manifest = require_course_and_manifest(state, slug)
    perms = get_course_permissions(request, course)
    if not perms.can_view_course:
        raise HTTPException(status_code=401, detail=t(manifest.language, "errors.message_401"))

    if manifest.assessments is None or manifest.assessments.final_exam is None:
        raise HTTPException(status_code=404, detail=t(manifest.language, "errors.message_404"))

    return _grade_and_persist_quiz(
        request,
        course,
        manifest,
        quiz_id=FINAL_EXAM_QUIZ_ID,
        rel_path=manifest.assessments.final_exam,
        raw_student_name=payload.student_name,
        answers=payload.answers,
    )
