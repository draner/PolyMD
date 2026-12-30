"""Typed bilingual ``quiz`` Markdown parser and server-side grader."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from polymd.markdown.exceptions import DocumentParseError
from polymd.markdown.exporter import confine_path_to_course
from polymd.markdown.frontmatter import split_frontmatter
from polymd.markdown.models import Diagnostic

_FENCE_OPEN_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})([^\n]*)$")
_SECTION_RE = re.compile(r"^##(?!#)\s+(.+?)\s*$")
_QUESTION_RE = re.compile(r"^####\s+Question\s+(\d+)\s*:\s*(.*?)\s*$", re.IGNORECASE)
_OPTION_RE = re.compile(r"^-\s+\[([ xX])\]\s+([A-D])\)\s*(.*?)\s*$")
_ANSWER_EN_RE = re.compile(r"^>\s*\*\*Answer\s*:\s*([A-Za-z0-9]+)\*\*\s*$", re.IGNORECASE)
_ANSWER_FR_RE = re.compile(
    r"^>\s*\*\*R[ée]ponse\s+exacte\s*:\s*([A-Za-z0-9]+)\*\*\s*$",
    re.IGNORECASE,
)
_EXPLANATION_EN_RE = re.compile(r"^>\s*\*Explanation\s*:\*\s*(.*)$", re.IGNORECASE)
_EXPLANATION_FR_RE = re.compile(
    r"^>\s*\*Explication\s+p[ée]dagogique\s*:\*\s*(.*)$",
    re.IGNORECASE,
)
_QUOTE_CONT_RE = re.compile(r"^>\s?(.*)$")


@dataclass(frozen=True)
class QuizOption:
    """Single multiple-choice option inside a quiz question."""

    letter: str
    text: str
    marked_correct: bool = False


@dataclass(frozen=True)
class QuizQuestion:
    """Parsed quiz question with options, canonical answer, and explanation."""

    number: int
    title: str
    section: str | None
    prompt: str
    options: tuple[QuizOption, ...]
    correct_answer: str
    explanation: str = ""
    is_bonus: bool = False


@dataclass(frozen=True)
class QuizDocument:
    """Parsed ``quiz`` Markdown document (formative quiz or final exam)."""

    title: str | None
    single_attempt: bool
    max_score: float | None
    bonus_from: int | None
    questions: tuple[QuizQuestion, ...]
    metadata: dict[str, Any]
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True)
class QuizQuestionResult:
    """Per-question grading outcome returned by :func:`grade_quiz`."""

    number: int
    title: str
    selected_answer: str | None
    correct_answer: str
    is_correct: bool
    is_bonus: bool
    explanation: str


@dataclass(frozen=True)
class QuizGradeResult:
    """Aggregate server-side grading outcome returned by :func:`grade_quiz`."""

    score: float
    total: float
    percentage: float
    raw_points: float
    regular_count: int
    bonus_count: int
    results: tuple[QuizQuestionResult, ...]


def _strip_outer_bold(text: str) -> str:
    """Strip a single enclosing ``**...**`` wrapper without breaking inner bold spans."""
    stripped = text.strip()
    if len(stripped) <= 4 or not (stripped.startswith("**") and stripped.endswith("**")):
        return stripped
    inner = stripped[2:-2]
    # Only strip if the opening ** actually pairs with the closing ** (no unescaped ** inside
    # that would close it early, like "**First** and **second**").
    if "**" in inner:
        return stripped
    return inner.strip()


def _parse_frontmatter_options(
    metadata: dict[str, Any],
    *,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> tuple[str | None, bool, float | None, int | None]:
    title: str | None = None
    raw_title = metadata.get("title")
    if raw_title is not None:
        if isinstance(raw_title, (str, int, float)) and not isinstance(raw_title, bool):
            title = str(raw_title).strip() or None
        else:
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="invalid_frontmatter_field",
                    message=(
                        f"Frontmatter field 'title' should be a scalar string, "
                        f"got {type(raw_title).__name__}."
                    ),
                    path=rel_path,
                )
            )

    single_attempt = False
    raw_single = metadata.get("single_attempt")
    if raw_single is not None:
        if isinstance(raw_single, bool):
            single_attempt = raw_single
        else:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="invalid_frontmatter_field",
                    message=(
                        f"Frontmatter field 'single_attempt' must be a boolean, "
                        f"got {type(raw_single).__name__}."
                    ),
                    path=rel_path,
                )
            )

    max_score: float | None = None
    raw_max = metadata.get("max_score")
    if raw_max is not None:
        if isinstance(raw_max, (int, float)) and not isinstance(raw_max, bool) and raw_max >= 0:
            max_score = float(raw_max)
        else:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="invalid_frontmatter_field",
                    message=(
                        "Frontmatter field 'max_score' must be a non-negative number or null."
                    ),
                    path=rel_path,
                )
            )

    bonus_from: int | None = None
    raw_bonus = metadata.get("bonus_from")
    if raw_bonus is not None:
        if isinstance(raw_bonus, int) and not isinstance(raw_bonus, bool) and raw_bonus >= 1:
            bonus_from = raw_bonus
        else:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="invalid_frontmatter_field",
                    message=(
                        "Frontmatter field 'bonus_from' must be a positive integer or null."
                    ),
                    path=rel_path,
                )
            )

    return title, single_attempt, max_score, bonus_from


def _count_body_start_line(raw_text: str, body: str) -> int:
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = normalized.split("\n")
    body_lines = body.split("\n")
    offset = len(raw_lines) - len(body_lines)
    return max(0, offset)


def _match_answer_blockquote(line: str) -> str | None:
    match = _ANSWER_EN_RE.match(line) or _ANSWER_FR_RE.match(line)
    if match is None:
        return None
    return match.group(1).strip()


def _match_explanation_blockquote(line: str) -> str | None:
    match = _EXPLANATION_EN_RE.match(line) or _EXPLANATION_FR_RE.match(line)
    if match is None:
        return None
    return match.group(1).strip()


def _finalize_question(
    *,
    number: int,
    title: str,
    section: str | None,
    heading_line: int,
    block_lines: list[tuple[int, str]],
    bonus_from: int | None,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> QuizQuestion:
    prompt_lines: list[str] = []
    options: list[QuizOption] = []
    seen_option_letters: set[str] = set()
    marked_letters: list[str] = []
    explicit_answers: list[tuple[int, str]] = []
    explanation_parts: list[str] = []
    in_options_or_quotes = False
    in_explanation = False

    for line_no, raw_line in block_lines:
        stripped = raw_line.strip()

        if in_explanation:
            if not stripped:
                in_explanation = False
                continue
            cont_match = _QUOTE_CONT_RE.match(stripped)
            if cont_match is not None:
                if _match_answer_blockquote(stripped) is not None:
                    in_explanation = False
                else:
                    part = cont_match.group(1).strip()
                    if part:
                        explanation_parts.append(part)
                    continue
            else:
                in_explanation = False

        if not stripped:
            continue

        opt_match = _OPTION_RE.match(stripped)
        if opt_match is not None:
            in_options_or_quotes = True
            marked = opt_match.group(1).lower() == "x"
            letter = opt_match.group(2)
            text = opt_match.group(3).strip()
            if letter in seen_option_letters:
                diagnostics.append(
                    Diagnostic(
                        severity="error",
                        code="duplicate_option",
                        message=f"Question {number} defines duplicate option '{letter}'.",
                        path=rel_path,
                        line=line_no,
                    )
                )
            else:
                seen_option_letters.add(letter)
                options.append(QuizOption(letter=letter, text=text, marked_correct=marked))
                if marked:
                    marked_letters.append(letter)
            continue

        ans_token = _match_answer_blockquote(stripped)
        if ans_token is not None:
            in_options_or_quotes = True
            explicit_answers.append((line_no, ans_token))
            continue

        expl_text = _match_explanation_blockquote(stripped)
        if expl_text is not None:
            in_options_or_quotes = True
            in_explanation = True
            if expl_text:
                explanation_parts.append(expl_text)
            continue

        if not in_options_or_quotes:
            prompt_lines.append(stripped)

    prompt = _strip_outer_bold(" ".join(prompt_lines))
    if not prompt:
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="empty_prompt",
                message=f"Question {number} has an empty prompt.",
                path=rel_path,
                line=heading_line,
            )
        )

    if len(options) < 2:
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="insufficient_options",
                message=f"Question {number} must have at least 2 options, found {len(options)}.",
                path=rel_path,
                line=heading_line,
            )
        )

    if len(marked_letters) > 1:
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="multiple_marked_answers",
                message=(
                    f"Question {number} marks multiple options as correct: "
                    f"{', '.join(marked_letters)}."
                ),
                path=rel_path,
                line=heading_line,
            )
        )

    option_letters = {opt.letter for opt in options}
    marked_answer: str | None = marked_letters[0] if len(marked_letters) == 1 else None
    explicit_answer: str | None = None

    if explicit_answers:
        distinct_explicit = {token.upper() for _, token in explicit_answers}
        first_line, first_token = explicit_answers[0]
        if len(distinct_explicit) > 1:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="conflicting_answer",
                    message=(
                        f"Question {number} specifies conflicting explicit answers: "
                        f"{', '.join(sorted(distinct_explicit))}."
                    ),
                    path=rel_path,
                    line=first_line,
                )
            )
        else:
            candidate = first_token.upper()
            if candidate not in {"A", "B", "C", "D"} or (
                option_letters and candidate not in option_letters
            ):
                diagnostics.append(
                    Diagnostic(
                        severity="error",
                        code="invalid_correct_answer",
                        message=(
                            f"Question {number} specifies invalid answer '{first_token}' "
                            f"(available options: {', '.join(opt.letter for opt in options) or 'none'})."
                        ),
                        path=rel_path,
                        line=first_line,
                    )
                )
            else:
                explicit_answer = candidate

    correct_answer = ""
    if marked_answer is not None and explicit_answer is not None:
        if marked_answer != explicit_answer:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="conflicting_answer",
                    message=(
                        f"Question {number} has conflicting correct answers: "
                        f"checkbox marks '{marked_answer}' but explicit answer specifies "
                        f"'{explicit_answer}'."
                    ),
                    path=rel_path,
                    line=heading_line,
                )
            )
        else:
            correct_answer = explicit_answer
    elif explicit_answer is not None:
        correct_answer = explicit_answer
    elif marked_answer is not None:
        correct_answer = marked_answer
    elif len(marked_letters) == 0 and not explicit_answers:
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="missing_correct_answer",
                message=f"Question {number} is missing a correct answer.",
                path=rel_path,
                line=heading_line,
            )
        )

    return QuizQuestion(
        number=number,
        title=title,
        section=section,
        prompt=prompt,
        options=tuple(options),
        correct_answer=correct_answer,
        explanation=" ".join(explanation_parts),
        is_bonus=(bonus_from is not None and number >= bonus_from),
    )


def parse_quiz(
    path: Path,
    *,
    course_root: Path | None = None,
    strict: bool = False,
) -> QuizDocument:
    """Parse a bilingual ``quiz`` Markdown document.

    - When ``course_root`` is provided, enforces path containment via
      :func:`polymd.markdown.exporter.confine_path_to_course`.
    - Records structural and semantic validation problems in ``diagnostics``.
    - Raises :class:`DocumentParseError` when ``strict=True`` and any error diagnostic exists.
    """
    if course_root is not None:
        safe_path = confine_path_to_course(path, course_root, must_exist=True)
        rel_path = safe_path.relative_to(course_root.resolve()).as_posix()
    else:
        safe_path = path.resolve()
        rel_path = path.name

    raw_text = safe_path.read_text(encoding="utf-8")
    parsed = split_frontmatter(raw_text, source=rel_path)
    body_offset = _count_body_start_line(raw_text, parsed.body)

    diagnostics: list[Diagnostic] = []
    title, single_attempt, max_score, bonus_from = _parse_frontmatter_options(
        parsed.metadata,
        rel_path=rel_path,
        diagnostics=diagnostics,
    )

    body_lines = parsed.body.split("\n")
    questions: list[QuizQuestion] = []
    seen_numbers: set[int] = set()
    current_section: str | None = None
    active_question: tuple[int, str, str | None, int, bool] | None = None
    active_lines: list[tuple[int, str]] = []

    fence_char: str | None = None
    fence_len = 0

    def _flush_active() -> None:
        nonlocal active_question, active_lines
        if active_question is None:
            return
        q_num, q_title, q_section, q_line, is_duplicate = active_question
        if not is_duplicate:
            question = _finalize_question(
                number=q_num,
                title=q_title,
                section=q_section,
                heading_line=q_line,
                block_lines=active_lines,
                bonus_from=bonus_from,
                rel_path=rel_path,
                diagnostics=diagnostics,
            )
            questions.append(question)
        active_question = None
        active_lines = []

    for idx, line in enumerate(body_lines):
        line_no = body_offset + idx + 1
        if fence_char is not None:
            close_re = re.compile(rf"^[ \t]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$")
            if close_re.match(line):
                fence_char = None
                fence_len = 0
            if active_question is not None:
                active_lines.append((line_no, line))
            continue

        open_match = _FENCE_OPEN_RE.match(line)
        if open_match is not None:
            fence_char = open_match.group(1)[0]
            fence_len = len(open_match.group(1))
            if active_question is not None:
                active_lines.append((line_no, line))
            continue

        section_match = _SECTION_RE.match(line.strip())
        if section_match is not None:
            _flush_active()
            current_section = section_match.group(1).strip()
            continue

        question_match = _QUESTION_RE.match(line.strip())
        if question_match is not None:
            _flush_active()
            q_num = int(question_match.group(1))
            q_title = question_match.group(2).strip()
            is_duplicate = q_num in seen_numbers
            if is_duplicate:
                diagnostics.append(
                    Diagnostic(
                        severity="error",
                        code="duplicate_question_number",
                        message=f"Duplicate question number {q_num}.",
                        path=rel_path,
                        line=line_no,
                    )
                )
            else:
                seen_numbers.add(q_num)
            active_question = (q_num, q_title, current_section, line_no, is_duplicate)
            continue

        if active_question is not None:
            active_lines.append((line_no, line))

    _flush_active()

    if not questions and not any(d.code == "duplicate_question_number" for d in diagnostics):
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="no_questions_found",
                message="Quiz document contains no questions.",
                path=rel_path,
            )
        )

    if strict:
        errors = [d for d in diagnostics if d.severity == "error"]
        if errors:
            summary = "; ".join(
                f"line {d.line}: {d.message}" if d.line is not None else d.message
                for d in errors
            )
            raise DocumentParseError(f"{rel_path}: {summary}")

    return QuizDocument(
        title=title,
        single_attempt=single_attempt,
        max_score=max_score,
        bonus_from=bonus_from,
        questions=tuple(questions),
        metadata=parsed.metadata,
        diagnostics=tuple(diagnostics),
    )


def grade_quiz(
    quiz: QuizDocument,
    submitted_answers: Mapping[int | str, str],
) -> QuizGradeResult:
    """Grade ``submitted_answers`` strictly server-side against ``quiz``.

    - Regular questions satisfy ``bonus_from is None or q.number < bonus_from``.
    - Bonus questions satisfy ``bonus_from is not None and q.number >= bonus_from``.
    - When ``max_score`` is set: ``total = max_score`` and ``score = min(max_score, raw_points)``.
    - When ``max_score`` is ``None``: ``total = regular_count`` and ``score = raw_points``
      (intentionally uncapped when bonus questions are answered correctly).
    - ``percentage = round((score / total) * 100, 2)`` when ``total > 0`` else ``0.0``.
    """
    normalized_answers: dict[str, str] = {}
    for key, value in submitted_answers.items():
        if isinstance(value, str):
            normalized_answers[str(key).strip()] = value

    results: list[QuizQuestionResult] = []
    raw_points = 0
    regular_count = 0
    bonus_count = 0

    for question in quiz.questions:
        is_bonus = quiz.bonus_from is not None and question.number >= quiz.bonus_from
        if is_bonus:
            bonus_count += 1
        else:
            regular_count += 1

        raw_selected = normalized_answers.get(str(question.number))
        selected = raw_selected.strip().upper() if raw_selected and raw_selected.strip() else None
        expected = question.correct_answer.strip().upper()
        is_correct = bool(selected is not None and expected and selected == expected)
        if is_correct:
            raw_points += 1

        results.append(
            QuizQuestionResult(
                number=question.number,
                title=question.title,
                selected_answer=selected,
                correct_answer=expected,
                is_correct=is_correct,
                is_bonus=is_bonus,
                explanation=question.explanation,
            )
        )

    raw_points_float = float(raw_points)
    if quiz.max_score is not None:
        total = float(quiz.max_score)
        score = min(float(quiz.max_score), raw_points_float)
    else:
        total = float(regular_count)
        score = raw_points_float

    percentage = round((score / total) * 100.0, 2) if total > 0 else 0.0

    return QuizGradeResult(
        score=score,
        total=total,
        percentage=percentage,
        raw_points=raw_points_float,
        regular_count=regular_count,
        bonus_count=bonus_count,
        results=tuple(results),
    )
