"""Tests for the typed bilingual quiz parser and server-side grader."""

from __future__ import annotations

from pathlib import Path

import pytest

from polymd.config.exceptions import PathTraversalError
from polymd.markdown import (
    DocumentParseError,
    FrontmatterError,
    QuizDocument,
    QuizGradeResult,
    QuizOption,
    QuizQuestion,
    QuizQuestionResult,
    grade_quiz,
    parse_quiz,
)


def test_markdown_package_reexports_quiz_symbols() -> None:
    for symbol in (
        QuizDocument,
        QuizGradeResult,
        QuizOption,
        QuizQuestion,
        QuizQuestionResult,
        grade_quiz,
        parse_quiz,
    ):
        assert symbol is not None


def test_parse_quiz_english_valid_fixture(tmp_path: Path) -> None:
    quiz_file = tmp_path / "quiz_en.md"
    quiz_file.write_text(
        "---\n"
        'title: "Session 1 Self-Check"\n'
        "single_attempt: true\n"
        "max_score: 20\n"
        "bonus_from: 3\n"
        "---\n\n"
        "## Section A: Core Concepts\n\n"
        "#### Question 1: Stateless vs Stateful Workflows\n"
        "**What is the key difference between a static pipeline and an agentic loop?**\n"
        "- [ ] A) A static pipeline cannot call Python functions.\n"
        "- [x] B) An agentic loop maintains state and iterates based on observations.\n"
        "- [ ] C) A static pipeline requires a cloud GPU.\n"
        "- [ ] D) An agentic loop never uses structured schemas.\n\n"
        "> **Answer: B**\n"
        "> *Explanation:* Static pipelines execute a fixed DAG, whereas agentic loops\n"
        "> feed observations back into the decision step.\n\n"
        "## Section B: Advanced\n\n"
        "#### Question 2 : Outer Bold Preservation\n"
        "**First** and **second** terms matter here.\n"
        "- [ ] A) Option one\n"
        "- [ ] B) Option two\n\n"
        "> **Answer: A**\n",
        encoding="utf-8",
    )

    doc = parse_quiz(quiz_file)
    assert isinstance(doc, QuizDocument)
    assert doc.title == "Session 1 Self-Check"
    assert doc.single_attempt is True
    assert doc.max_score == 20.0
    assert doc.bonus_from == 3
    assert doc.diagnostics == ()
    assert len(doc.questions) == 2

    q1 = doc.questions[0]
    assert q1.number == 1
    assert q1.title == "Stateless vs Stateful Workflows"
    assert q1.section == "Section A: Core Concepts"
    assert q1.prompt == "What is the key difference between a static pipeline and an agentic loop?"
    assert q1.options == (
        QuizOption(letter="A", text="A static pipeline cannot call Python functions.", marked_correct=False),
        QuizOption(
            letter="B",
            text="An agentic loop maintains state and iterates based on observations.",
            marked_correct=True,
        ),
        QuizOption(letter="C", text="A static pipeline requires a cloud GPU.", marked_correct=False),
        QuizOption(letter="D", text="An agentic loop never uses structured schemas.", marked_correct=False),
    )
    assert q1.correct_answer == "B"
    assert q1.explanation == (
        "Static pipelines execute a fixed DAG, whereas agentic loops "
        "feed observations back into the decision step."
    )
    assert q1.is_bonus is False

    q2 = doc.questions[1]
    assert q2.number == 2
    assert q2.title == "Outer Bold Preservation"
    assert q2.section == "Section B: Advanced"
    assert q2.prompt == "**First** and **second** terms matter here."
    assert q2.correct_answer == "A"
    assert q2.explanation == ""
    assert q2.is_bonus is False


def test_parse_quiz_french_crlf_accents_and_checkbox_fallback(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    quiz_file = course_root / "sessions" / "02" / "quiz.md"
    quiz_file.parent.mkdir(parents=True)
    content = (
        "---\r\n"
        'title: "Évaluation finale — Séance 2"\r\n'
        "bonus_from: 2\r\n"
        "---\r\n\r\n"
        "## Partie 1 : Notions clés\r\n\r\n"
        "#### Question 1 : Encodage UTF-8\r\n"
        "**Quelle affirmation est vraie à propos d'UTF-8 ?**\r\n"
        "- [ ] A) Il ne gère que l'ASCII.\r\n"
        "- [x] B) Il encode les caractères accentués comme é, è et ç.\r\n"
        "- [ ] C) Il est incompatible avec Markdown.\r\n\r\n"
        "> **Réponse exacte : B**\r\n"
        "> *Explication pédagogique :* UTF-8 est rétrocompatible avec ASCII\r\n"
        "> et supporte l'ensemble d'Unicode.\r\n\r\n"
        "#### Question 2 : Question bonus (case cochée seule)\r\n"
        "Quel format conserve les métadonnées ?\r\n"
        "- [ ] A) CSV brut\r\n"
        "- [x] B) Frontmatter YAML\r\n"
    )
    quiz_file.write_bytes(content.encode("utf-8"))

    doc = parse_quiz(quiz_file, course_root=course_root)
    assert doc.title == "Évaluation finale — Séance 2"
    assert doc.single_attempt is False
    assert doc.max_score is None
    assert doc.bonus_from == 2
    assert doc.diagnostics == ()
    assert len(doc.questions) == 2

    q1 = doc.questions[0]
    assert q1.section == "Partie 1 : Notions clés"
    assert q1.prompt == "Quelle affirmation est vraie à propos d'UTF-8 ?"
    assert q1.correct_answer == "B"
    assert q1.explanation == (
        "UTF-8 est rétrocompatible avec ASCII et supporte l'ensemble d'Unicode."
    )
    assert q1.is_bonus is False

    q2 = doc.questions[1]
    assert q2.correct_answer == "B"
    assert q2.is_bonus is True


def test_parse_quiz_without_frontmatter_uses_defaults(tmp_path: Path) -> None:
    quiz_file = tmp_path / "plain_quiz.md"
    quiz_file.write_text(
        "#### Question 1: Simple\n"
        "Pick A.\n"
        "- [x] A) Yes\n"
        "- [ ] B) No\n",
        encoding="utf-8",
    )

    doc = parse_quiz(quiz_file)
    assert doc.title is None
    assert doc.single_attempt is False
    assert doc.max_score is None
    assert doc.bonus_from is None
    assert doc.metadata == {}
    assert doc.diagnostics == ()
    assert len(doc.questions) == 1
    assert doc.questions[0].correct_answer == "A"


def test_parse_quiz_enforces_course_root_confinement_and_frontmatter_errors(
    tmp_path: Path,
) -> None:
    course_root = tmp_path / "course"
    course_root.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("#### Question 1: Escape\nPrompt\n- [x] A) 1\n- [ ] B) 2\n", encoding="utf-8")

    with pytest.raises(PathTraversalError):
        parse_quiz(outside, course_root=course_root)

    bad_yaml = course_root / "bad.md"
    bad_yaml.write_text("---\ntitle: [unclosed\n---\n", encoding="utf-8")
    with pytest.raises(FrontmatterError):
        parse_quiz(bad_yaml, course_root=course_root)


def test_parse_quiz_reports_all_validation_errors(tmp_path: Path) -> None:
    quiz_file = tmp_path / "invalid.md"
    quiz_file.write_text(
        "---\n"
        'single_attempt: "yes"\n'
        "max_score: -5\n"
        "bonus_from: 0\n"
        "---\n\n"
        "#### Question 1: Valid base\n"
        "Base prompt\n"
        "- [x] A) One\n"
        "- [ ] B) Two\n\n"
        "#### Question 1: Duplicate number\n"
        "Dup prompt\n"
        "- [x] A) One\n"
        "- [ ] B) Two\n\n"
        "#### Question 2: Empty prompt\n"
        "- [x] A) One\n"
        "- [ ] B) Two\n\n"
        "#### Question 3: Too few options\n"
        "Only one choice\n"
        "- [x] A) Lonely\n\n"
        "#### Question 4: Missing answer\n"
        "No answer marked\n"
        "- [ ] A) One\n"
        "- [ ] B) Two\n\n"
        "#### Question 5: Invalid answer letter\n"
        "Letter out of range\n"
        "- [ ] A) One\n"
        "- [ ] B) Two\n"
        "> **Answer: Z**\n\n"
        "#### Question 6: Multiple checkboxes\n"
        "Two checked\n"
        "- [x] A) One\n"
        "- [x] B) Two\n\n"
        "#### Question 7: Conflicting EN answer\n"
        "Disagreement\n"
        "- [x] A) One\n"
        "- [ ] B) Two\n"
        "> **Answer: B**\n\n"
        "#### Question 8: Conflicting FR answer\n"
        "Désaccord\n"
        "- [x] A) Un\n"
        "- [ ] B) Deux\n"
        "> **Réponse exacte : B**\n",
        encoding="utf-8",
    )

    doc = parse_quiz(quiz_file)
    codes = [d.code for d in doc.diagnostics if d.severity == "error"]
    assert codes.count("invalid_frontmatter_field") == 3
    assert "duplicate_question_number" in codes
    assert "empty_prompt" in codes
    assert "insufficient_options" in codes
    assert "missing_correct_answer" in codes
    assert "invalid_correct_answer" in codes
    assert "multiple_marked_answers" in codes
    assert codes.count("conflicting_answer") == 2

    # Duplicate question number 1 is skipped so question numbers stay unique.
    assert [q.number for q in doc.questions] == [1, 2, 3, 4, 5, 6, 7, 8]
    # Invalid explicit answer must not become the question's graded correct_answer.
    q5 = next(q for q in doc.questions if q.number == 5)
    assert q5.correct_answer == ""

    with pytest.raises(DocumentParseError):
        parse_quiz(quiz_file, strict=True)


def test_parse_quiz_empty_document_emits_warning_only(tmp_path: Path) -> None:
    empty_file = tmp_path / "empty.md"
    empty_file.write_text("# Empty quiz\n\nNothing yet.\n", encoding="utf-8")

    doc = parse_quiz(empty_file, strict=True)
    assert doc.questions == ()
    assert len(doc.diagnostics) == 1
    assert doc.diagnostics[0].severity == "warning"
    assert doc.diagnostics[0].code == "no_questions_found"


def test_parse_quiz_reports_duplicate_options_and_conflicting_explicit_answers(
    tmp_path: Path,
) -> None:
    quiz_file = tmp_path / "dup_opt.md"
    quiz_file.write_text(
        "#### Question 1: Dup option\n"
        "Prompt\n"
        "- [ ] A) First A\n"
        "- [ ] A) Second A\n"
        "- [ ] B) B\n"
        "> **Answer: A**\n"
        "> **Answer: B**\n",
        encoding="utf-8",
    )

    doc = parse_quiz(quiz_file)
    codes = {d.code for d in doc.diagnostics if d.severity == "error"}
    assert "duplicate_option" in codes
    assert "conflicting_answer" in codes


def test_grade_quiz_max_score_cap_and_bonus_uncapped() -> None:
    questions = (
        QuizQuestion(
            number=1,
            title="Q1",
            section="S1",
            prompt="P1",
            options=(QuizOption("A", "a"), QuizOption("B", "b")),
            correct_answer="B",
            explanation="Because B.",
            is_bonus=False,
        ),
        QuizQuestion(
            number=2,
            title="Q2",
            section="S1",
            prompt="P2",
            options=(QuizOption("A", "a"), QuizOption("B", "b")),
            correct_answer="A",
            explanation="Because A.",
            is_bonus=False,
        ),
        QuizQuestion(
            number=3,
            title="Q3 Bonus",
            section="Bonus",
            prompt="P3",
            options=(QuizOption("A", "a"), QuizOption("B", "b")),
            correct_answer="C",
            explanation="Bonus explanation.",
            is_bonus=True,
        ),
    )

    # max_score=None: total = regular_count (2), score = raw_points (3) -> 150.0%
    uncapped_quiz = QuizDocument(
        title="Bonus Uncapped",
        single_attempt=False,
        max_score=None,
        bonus_from=3,
        questions=questions,
        metadata={},
        diagnostics=(),
    )
    uncapped_result = grade_quiz(uncapped_quiz, {1: " b ", "2": "a", "3": "c", "99": "A"})
    assert isinstance(uncapped_result, QuizGradeResult)
    assert uncapped_result.regular_count == 2
    assert uncapped_result.bonus_count == 1
    assert uncapped_result.raw_points == 3.0
    assert uncapped_result.total == 2.0
    assert uncapped_result.score == 3.0
    assert uncapped_result.percentage == 150.0
    assert uncapped_result.results == (
        QuizQuestionResult(
            number=1,
            title="Q1",
            selected_answer="B",
            correct_answer="B",
            is_correct=True,
            is_bonus=False,
            explanation="Because B.",
        ),
        QuizQuestionResult(
            number=2,
            title="Q2",
            selected_answer="A",
            correct_answer="A",
            is_correct=True,
            is_bonus=False,
            explanation="Because A.",
        ),
        QuizQuestionResult(
            number=3,
            title="Q3 Bonus",
            selected_answer="C",
            correct_answer="C",
            is_correct=True,
            is_bonus=True,
            explanation="Bonus explanation.",
        ),
    )

    # max_score=2: score capped at 2.0 even though raw_points is 3.0
    capped_quiz = QuizDocument(
        title="Bonus Capped",
        single_attempt=True,
        max_score=2.0,
        bonus_from=3,
        questions=questions,
        metadata={},
        diagnostics=(),
    )
    capped_result = grade_quiz(capped_quiz, {"1": "B", "2": "A", "3": "C"})
    assert capped_result.raw_points == 3.0
    assert capped_result.total == 2.0
    assert capped_result.score == 2.0
    assert capped_result.percentage == 100.0

    # Partial answers with blank selection
    partial_result = grade_quiz(uncapped_quiz, {"1": "B", "2": "   "})
    assert partial_result.raw_points == 1.0
    assert partial_result.score == 1.0
    assert partial_result.total == 2.0
    assert partial_result.percentage == 50.0
    assert partial_result.results[1].selected_answer is None
    assert partial_result.results[1].is_correct is False
    assert partial_result.results[2].selected_answer is None


def test_grade_quiz_zero_total_returns_zero_percentage() -> None:
    empty_quiz = QuizDocument(
        title="Empty",
        single_attempt=False,
        max_score=None,
        bonus_from=None,
        questions=(),
        metadata={},
        diagnostics=(),
    )
    result = grade_quiz(empty_quiz, {"1": "A"})
    assert result.score == 0.0
    assert result.total == 0.0
    assert result.percentage == 0.0
    assert result.raw_points == 0.0
    assert result.regular_count == 0
    assert result.bonus_count == 0
    assert result.results == ()

    # All questions marked as bonus with max_score=None -> regular_count=0 -> total=0.0
    bonus_only_quiz = QuizDocument(
        title="Bonus Only",
        single_attempt=False,
        max_score=None,
        bonus_from=1,
        questions=(
            QuizQuestion(
                number=1,
                title="B1",
                section=None,
                prompt="P",
                options=(QuizOption("A", "a"), QuizOption("B", "b")),
                correct_answer="A",
                is_bonus=True,
            ),
        ),
        metadata={},
        diagnostics=(),
    )
    bonus_only_result = grade_quiz(bonus_only_quiz, {"1": "A"})
    assert bonus_only_result.raw_points == 1.0
    assert bonus_only_result.score == 1.0
    assert bonus_only_result.total == 0.0
    assert bonus_only_result.percentage == 0.0
