"""CLI integration tests for ``polymd init`` and ``polymd validate``."""

from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from polymd.cli import app
from polymd.config import load_course_manifest

runner = CliRunner()

EXPECTED_SCAFFOLD_FILES = (
    "course.yaml",
    "README.md",
    ".gitignore",
    ".forgejo/workflows/build-slides.yml",
    ".github/workflows/build-slides.yml",
    "lessons/01_intro.md",
    "slides/session_01.md",
    "labs/01_lab.md",
    "labs/starter_note.txt",
    "assessments/session_01_quiz.md",
    "solutions/01_solution.md",
    "docs/cheatsheet.md",
    "data/references/sample_item.md",
)


def test_init_scaffolds_complete_english_course(tmp_path: Path) -> None:
    target = tmp_path / "my-course"

    result = runner.invoke(app, ["init", str(target)])

    assert result.exit_code == 0, result.output
    for rel_path in EXPECTED_SCAFFOLD_FILES:
        assert (target / rel_path).is_file(), f"Missing scaffolded file: {rel_path}"

    manifest = load_course_manifest(target)
    assert manifest.language == "en"
    assert manifest.code == "COURSE-101"

    for wf in (
        target / ".forgejo" / "workflows" / "build-slides.yml",
        target / ".github" / "workflows" / "build-slides.yml",
    ):
        parsed = yaml.safe_load(wf.read_text(encoding="utf-8"))
        assert isinstance(parsed, dict)
        assert "jobs" in parsed


def test_init_supports_french_custom_title_and_code(tmp_path: Path) -> None:
    target = tmp_path / "cours-fr"
    custom_title = 'Ingénierie "IA" : Agents & Outils'
    custom_code = "ING-42"

    result = runner.invoke(
        app,
        ["init", str(target), "--lang", "fr", "--title", custom_title, "--code", custom_code],
    )

    assert result.exit_code == 0, result.output
    for rel_path in EXPECTED_SCAFFOLD_FILES:
        assert (target / rel_path).is_file(), f"Missing scaffolded file: {rel_path}"

    manifest = load_course_manifest(target)
    assert manifest.language == "fr"
    assert manifest.title == custom_title
    assert manifest.code == custom_code
    assert custom_title in (target / "README.md").read_text(encoding="utf-8")
    assert "Réponse exacte" in (target / "assessments" / "session_01_quiz.md").read_text(
        encoding="utf-8"
    )


def test_init_refuses_non_empty_directory_without_force(tmp_path: Path) -> None:
    target = tmp_path / "existing"
    target.mkdir()
    sentinel = target / "keep.txt"
    sentinel.write_text("important", encoding="utf-8")

    result = runner.invoke(app, ["init", str(target)])

    assert result.exit_code == 1
    assert sentinel.read_text(encoding="utf-8") == "important"
    assert not (target / "course.yaml").exists()


def test_init_overwrites_non_empty_directory_with_force(tmp_path: Path) -> None:
    target = tmp_path / "existing"
    target.mkdir()
    (target / "keep.txt").write_text("old", encoding="utf-8")

    result = runner.invoke(app, ["init", str(target), "--force"])

    assert result.exit_code == 0, result.output
    assert (target / "course.yaml").is_file()


def test_init_rejects_unsupported_language(tmp_path: Path) -> None:
    target = tmp_path / "bad-lang"

    result = runner.invoke(app, ["init", str(target), "--lang", "es"])

    assert result.exit_code == 1
    assert not target.exists()


def test_init_rejects_existing_file_as_target(tmp_path: Path) -> None:
    target = tmp_path / "a-file"
    target.write_text("not a directory", encoding="utf-8")

    result = runner.invoke(app, ["init", str(target), "--force"])

    assert result.exit_code == 1


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_scaffolded_course_passes_validate(tmp_path: Path, lang: str) -> None:
    target = tmp_path / f"course-{lang}"
    init_result = runner.invoke(app, ["init", str(target), "--lang", lang])
    assert init_result.exit_code == 0, init_result.output

    val_result = runner.invoke(app, ["validate", str(target)])

    assert val_result.exit_code == 0, val_result.output
    assert "warning" in val_result.output.lower()


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_full_valid_course(course_dir: Path) -> None:
    _write(
        course_dir / "course.yaml",
        """schema_version: "1"
title: "Full Valid Course"
language: "en"
sessions:
  - id: "s1"
    title: "Session One"
    lesson: "lessons/s1.md"
    slides:
      source: "slides/s1.md"
      html: "slides/s1.html"
      pdf: "slides/s1.pdf"
    lab: "labs/s1.md"
    quiz: "quizzes/s1.md"
    solution: "solutions/s1.md"
resources:
  pages:
    - id: "guide"
      title: "Guide"
      file: "docs/guide.md"
  collections:
    - id: "refs"
      title: "Refs"
      dir: "data/refs"
assessments:
  rubric: "assessments/rubric.md"
  peer_review: "assessments/peer.md"
  final_exam: "assessments/final.md"
  reports:
    dir: "evaluations/2026"
""",
    )
    _write(course_dir / "lessons/s1.md", "---\ntitle: L1\n---\n# Lesson\n")
    _write(course_dir / "slides/s1.md", "---\nmarp: true\nsize: 16:9\n---\n# Slide\n")
    _write(course_dir / "slides/s1.html", "<html></html>\n")
    (course_dir / "slides/s1.pdf").write_bytes(b"%PDF-1.4\n")
    _write(
        course_dir / "labs/s1.md",
        "---\ntitle: Lab 1\ndownloads:\n  - label: Data\n    path: labs/data.txt\n---\n# Lab\n",
    )
    _write(course_dir / "labs/data.txt", "sample")
    _write(
        course_dir / "quizzes/s1.md",
        """---
title: Q1
---
#### Question 1: Check
**Is this valid?**
- [x] A) Yes
- [ ] B) No

> **Answer: A**
""",
    )
    _write(course_dir / "solutions/s1.md", "---\ntitle: Sol 1\n---\n# Solution\n")
    _write(course_dir / "docs/guide.md", "---\ntitle: Guide\n---\n# Guide\n")
    _write(
        course_dir / "data/refs/item1.md",
        "---\nid: r1\ntitle: Item 1\ncategory: core\n---\nBody\n",
    )
    _write(course_dir / "assessments/rubric.md", "---\ntitle: Rubric\n---\n# Rubric\n")
    _write(course_dir / "assessments/peer.md", "---\ntitle: Peer\n---\n# Peer\n")
    _write(
        course_dir / "assessments/final.md",
        """---
title: Final
single_attempt: true
---
#### Question 1: Final
**Pick B.**
- [ ] A) No
- [x] B) Yes

> **Answer: B**
""",
    )
    _write(
        course_dir / "evaluations/2026/README.md",
        "---\ncohort: '2026'\nmax_score: 20\ncriteria:\n  - key: c1\n    label: Code\n    max: 20\n---\n# Cohort\n",
    )
    _write(
        course_dir / "evaluations/2026/report_a.md",
        "---\nid: t1\nname: Team A\nscores:\n  c1: 18\n---\nGreat work.\n",
    )


def test_validate_strict_passes_complete_course_with_zero_warnings(tmp_path: Path) -> None:
    course_dir = tmp_path / "full-course"
    _build_full_valid_course(course_dir)

    result = runner.invoke(app, ["validate", "--strict", str(course_dir)])

    assert result.exit_code == 0, result.output
    assert "0 error(s), 0 warning(s)" in result.output


def test_validate_fails_on_missing_or_invalid_course_yaml(tmp_path: Path) -> None:
    missing_dir = tmp_path / "no-manifest"
    missing_dir.mkdir()
    assert runner.invoke(app, ["validate", str(missing_dir)]).exit_code == 1

    bad_dir = tmp_path / "bad-manifest"
    _write(bad_dir / "course.yaml", "schema_version: '99'\ntitle: ''\n")
    result = runner.invoke(app, ["validate", str(bad_dir)])
    assert result.exit_code == 1
    assert "ERROR" in result.output


def test_validate_fails_on_missing_referenced_files_and_slide_artifacts(tmp_path: Path) -> None:
    course_dir = tmp_path / "missing-refs"
    _build_full_valid_course(course_dir)
    (course_dir / "lessons/s1.md").unlink()
    (course_dir / "slides/s1.html").unlink()
    (course_dir / "slides/s1.pdf").unlink()

    result = runner.invoke(app, ["validate", str(course_dir)])

    assert result.exit_code == 1
    assert "missing_file" in result.output
    assert "missing_slide_html" in result.output
    assert "missing_slide_pdf" in result.output


def test_validate_fails_on_malformed_frontmatter(tmp_path: Path) -> None:
    course_dir = tmp_path / "bad-frontmatter"
    _build_full_valid_course(course_dir)
    _write(course_dir / "lessons/s1.md", "---\ntitle: [unclosed\n---\n# Broken\n")

    result = runner.invoke(app, ["validate", str(course_dir)])

    assert result.exit_code == 1
    assert "invalid_frontmatter" in result.output


def test_validate_fails_on_duplicate_missing_and_conflicting_quiz_answers(tmp_path: Path) -> None:
    course_dir = tmp_path / "bad-quiz"
    _build_full_valid_course(course_dir)
    _write(
        course_dir / "quizzes/s1.md",
        """---
title: Broken Quiz
---
#### Question 1: Duplicate A
**First**
- [x] A) Yes
- [ ] B) No

> **Answer: B**

#### Question 1: Duplicate B
**Second**
- [x] A) Yes
- [ ] B) No

#### Question 2: Missing Answer
**Third**
- [ ] A) Yes
- [ ] B) No
""",
    )

    result = runner.invoke(app, ["validate", str(course_dir)])

    assert result.exit_code == 1
    assert "duplicate_question_number" in result.output
    assert "conflicting_answer" in result.output
    assert "missing_correct_answer" in result.output


def test_validate_fails_on_path_traversal_in_manifest_and_lab(tmp_path: Path) -> None:
    manifest_dir = tmp_path / "traversal-manifest"
    _write(
        manifest_dir / "course.yaml",
        """schema_version: "1"
title: "Traversal Test"
sessions:
  - id: "s1"
    title: "S1"
    lesson: "../secret.md"
""",
    )
    _write(tmp_path / "secret.md", "top secret")
    res_manifest = runner.invoke(app, ["validate", str(manifest_dir)])
    assert res_manifest.exit_code == 1

    lab_dir = tmp_path / "traversal-lab"
    _build_full_valid_course(lab_dir)
    _write(
        lab_dir / "labs/s1.md",
        "---\ntitle: Lab\ndownloads:\n  - label: Escape\n    path: ../../secret.md\n---\n# Lab\n",
    )
    res_lab = runner.invoke(app, ["validate", str(lab_dir)])
    assert res_lab.exit_code == 1
    assert "path_traversal" in res_lab.output


def test_validate_strict_fails_on_uncompiled_slides_and_collection_fallback(tmp_path: Path) -> None:
    course_dir = tmp_path / "warn-course"
    _build_full_valid_course(course_dir)
    # Uncompiled slides (source only)
    _write(
        course_dir / "course.yaml",
        (course_dir / "course.yaml")
        .read_text(encoding="utf-8")
        .replace('      html: "slides/s1.html"\n      pdf: "slides/s1.pdf"\n', ""),
    )
    # Collection item missing explicit id/title
    _write(course_dir / "data/refs/fallback_note.md", "---\ncategory: misc\n---\nBody\n")

    normal = runner.invoke(app, ["validate", str(course_dir)])
    assert normal.exit_code == 0, normal.output
    assert "uncompiled_slides" in normal.output
    assert "missing_collection_id" in normal.output
    assert "missing_collection_title" in normal.output

    strict = runner.invoke(app, ["validate", "--strict", str(course_dir)])
    assert strict.exit_code == 1
    assert "Validation failed: 0 error(s), 3 warning(s)." in strict.output


def test_validate_catches_invalid_final_exam_in_assessments(tmp_path: Path) -> None:
    course_dir = tmp_path / "bad-final-exam"
    _build_full_valid_course(course_dir)
    _write(
        course_dir / "assessments/final.md",
        """---
title: Broken Final
single_attempt: true
---
#### Question 1: Missing Answer
**Prompt**
- [ ] A) Option A
- [ ] B) Option B
""",
    )

    result = runner.invoke(app, ["validate", str(course_dir)])

    assert result.exit_code == 1
    assert "assessments/final.md" in result.output


def test_validate_catches_symlink_escape(tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text("# Secret\n", encoding="utf-8")

    course_dir = tmp_path / "symlink-course"
    _build_full_valid_course(course_dir)
    lesson_path = course_dir / "lessons/s1.md"
    lesson_path.unlink()
    try:
        lesson_path.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation is not permitted on this host.")

    result = runner.invoke(app, ["validate", str(course_dir)])

    assert result.exit_code == 1
    assert "path_traversal" in result.output


def test_validate_fails_on_nonexistent_course_directory(tmp_path: Path) -> None:
    result = runner.invoke(app, ["validate", str(tmp_path / "does-not-exist")])
    assert result.exit_code == 1


def test_wheel_packages_all_scaffold_template_assets(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    out_dir = tmp_path / "dist"
    proc = subprocess.run(
        ["uv", "build", "--wheel", "--offline", "--out-dir", str(out_dir)],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout

    wheels = list(out_dir.glob("polymd-*.whl"))
    assert len(wheels) == 1
    with zipfile.ZipFile(wheels[0]) as zf:
        names = set(zf.namelist())

    required = {
        "polymd/templates_scaffold/gitignore.tmpl",
        "polymd/templates_scaffold/workflows/forgejo-build-slides.yml",
        "polymd/templates_scaffold/workflows/github-build-slides.yml",
        "polymd/templates_scaffold/en/course.yaml",
        "polymd/templates_scaffold/en/README.md",
        "polymd/templates_scaffold/en/assessments/session_01_quiz.md",
        "polymd/templates_scaffold/fr/course.yaml",
        "polymd/templates_scaffold/fr/README.md",
        "polymd/templates_scaffold/fr/assessments/session_01_quiz.md",
    }
    missing = required - names
    assert not missing, f"Missing scaffold assets in wheel: {sorted(missing)}"
