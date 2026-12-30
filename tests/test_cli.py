"""CLI integration tests for ``polymd`` commands (``init``, ``validate``, ``build-slides``, ``serve``)."""

from __future__ import annotations

import re
import subprocess
import zipfile
from pathlib import Path
from typing import Any

import pytest
import yaml
from typer.testing import CliRunner

import polymd.cli as cli_module
from polymd.cli import app
from polymd.config import contrast_ratio, load_course_manifest

runner = CliRunner()

EXPECTED_SCAFFOLD_FILES = (
    "course.yaml",
    "README.md",
    ".gitignore",
    ".forgejo/workflows/build-slides.yml",
    ".github/workflows/build-slides.yml",
    "lessons/01_intro.md",
    "slides/session_01.md",
    "slides/session_01.html",
    "labs/01_lab.md",
    "labs/starter_note.txt",
    "assessments/session_01_quiz.md",
    "assessments/rubric.md",
    "assessments/peer_review.md",
    "assessments/final_exam.md",
    "evaluations/2026/README.md",
    "evaluations/2026/report_team_alpha.md",
    "solutions/01_solution.md",
    "docs/cheatsheet.md",
    "data/references/sample_item.md",
)


FORBIDDEN_CDNS = (
    "cdn.tailwindcss.com",
    "cdn.jsdelivr.net",
    "unpkg.com",
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "cdnjs.cloudflare.com",
)


_LICENSE_COMMENT_RE = re.compile(
    r"/\*!!\s*License:\s*https://unpkg\.com/@marp-team/marp-cli@[^*\s]+/lib/bespoke\.js\.LICENSE\.txt\s*\*/"
)


def _assert_real_offline_marp_html(html: str, *, min_slides: int = 5) -> None:
    sanitized = _LICENSE_COMMENT_RE.sub("", html)
    for cdn in FORBIDDEN_CDNS:
        assert cdn not in sanitized, f"Forbidden CDN '{cdn}' found in compiled slide HTML"
    assert not re.search(r'<script[^>]+src=["\']https?://', sanitized, re.IGNORECASE)
    assert not re.search(r'<link[^>]+href=["\']https?://', sanitized, re.IGNORECASE)
    assert not re.search(r'<img[^>]+src=["\']https?://', sanitized, re.IGNORECASE)
    assert not re.search(r'url\(["\']?https?://', sanitized, re.IGNORECASE)
    assert "bespoke-marp-note" in html, "Expected Marp Bespoke speaker notes markup"
    assert len(re.findall(r"<section\b", html)) >= min_slides
    assert "minimal offline precompiled placeholder" not in html.lower()


def test_init_scaffolds_complete_english_course(tmp_path: Path) -> None:
    target = tmp_path / "my-course"

    result = runner.invoke(app, ["init", str(target)])

    assert result.exit_code == 0, result.output
    for rel_path in EXPECTED_SCAFFOLD_FILES:
        assert (target / rel_path).is_file(), f"Missing scaffolded file: {rel_path}"

    manifest = load_course_manifest(target)
    assert manifest.language == "en"
    assert manifest.code == "COURSE-101"
    assert manifest.theme.accent == "#1e3a8a"
    assert manifest.theme.accent_dark == "#93c5fd"
    assert manifest.theme.mode == "auto"
    assert manifest.theme.font == "editorial"
    assert contrast_ratio(manifest.theme.accent, "#ffffff") >= 4.5
    assert contrast_ratio(manifest.theme.accent_dark, "#1c1b18") >= 4.5
    assert manifest.layout.sidebar_collapsed is False
    assert manifest.layout.show_toc is True
    assert manifest.layout.show_durations is True
    assert manifest.layout.content_width == "standard"
    assert manifest.has_resources()
    assert manifest.has_assessments()
    assert manifest.assessments is not None
    assert manifest.assessments.rubric == "assessments/rubric.md"
    assert manifest.assessments.peer_review == "assessments/peer_review.md"
    assert manifest.assessments.final_exam == "assessments/final_exam.md"
    assert manifest.assessments.reports is not None
    assert manifest.assessments.reports.dir == "evaluations/2026"

    slides_html = (target / "slides" / "session_01.html").read_text(encoding="utf-8")
    _assert_real_offline_marp_html(slides_html, min_slides=5)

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
        [
            "init",
            str(target),
            "--template",
            "full",
            "--lang",
            "fr",
            "--title",
            custom_title,
            "--code",
            custom_code,
        ],
    )

    assert result.exit_code == 0, result.output
    for rel_path in EXPECTED_SCAFFOLD_FILES:
        assert (target / rel_path).is_file(), f"Missing scaffolded file: {rel_path}"

    manifest = load_course_manifest(target)
    assert manifest.language == "fr"
    assert manifest.title == custom_title
    assert manifest.code == custom_code
    assert manifest.theme.accent_dark is not None
    assert contrast_ratio(manifest.theme.accent, "#ffffff") >= 4.5
    assert contrast_ratio(manifest.theme.accent_dark, "#1c1b18") >= 4.5
    assert manifest.has_resources()
    assert manifest.has_assessments()
    assert custom_title in (target / "README.md").read_text(encoding="utf-8")
    quiz_text = (target / "assessments" / "session_01_quiz.md").read_text(encoding="utf-8")
    assert "> **Answer: B**" in quiz_text
    assert "> *Explanation:*" in quiz_text
    final_exam_text = (target / "assessments" / "final_exam.md").read_text(encoding="utf-8")
    assert "> **Answer:" in final_exam_text
    slides_html = (target / "slides" / "session_01.html").read_text(encoding="utf-8")
    _assert_real_offline_marp_html(slides_html, min_slides=5)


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


def test_init_rejects_unknown_template(tmp_path: Path) -> None:
    target = tmp_path / "bad-template"

    result = runner.invoke(app, ["init", str(target), "--template", "minimal"])

    assert result.exit_code == 1
    assert "minimal" in result.output
    assert "full" in result.output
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

    val_result = runner.invoke(app, ["validate", "--strict", str(target)])

    assert val_result.exit_code == 0, val_result.output
    assert "0 error(s), 0 warning(s)" in val_result.output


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

    scaffold_content_files = (
        "course.yaml",
        "README.md",
        "lessons/01_intro.md",
        "slides/session_01.md",
        "slides/session_01.html",
        "labs/01_lab.md",
        "labs/starter_note.txt",
        "assessments/session_01_quiz.md",
        "assessments/rubric.md",
        "assessments/peer_review.md",
        "assessments/final_exam.md",
        "evaluations/2026/README.md",
        "evaluations/2026/report_team_alpha.md",
        "solutions/01_solution.md",
        "docs/cheatsheet.md",
        "data/references/sample_item.md",
    )
    required = {
        "polymd/templates_scaffold/gitignore.tmpl",
        "polymd/templates_scaffold/workflows/forgejo-build-slides.yml",
        "polymd/templates_scaffold/workflows/github-build-slides.yml",
        *(f"polymd/templates_scaffold/full/en/{rel}" for rel in scaffold_content_files),
        *(f"polymd/templates_scaffold/full/fr/{rel}" for rel in scaffold_content_files),
    }
    missing = required - names
    assert not missing, f"Missing scaffold assets in wheel: {sorted(missing)}"
    legacy = {
        name
        for name in names
        if name.startswith(("polymd/templates_scaffold/en/", "polymd/templates_scaffold/fr/"))
    }
    assert not legacy, f"Unexpected legacy scaffold assets in wheel: {sorted(legacy)}"

    removed_frontend = {
        name
        for name in names
        if name.startswith(
            (
                "polymd/web/static/vendor/tailwind/",
                "polymd/web/static/vendor/alpine/",
            )
        )
        or name
        in {
            "polymd/web/static/css/polymd.css",
            "polymd/web/static/js/polymd.js",
            "polymd/web/templates/partials/course_nav.html",
        }
    }
    assert not removed_frontend, f"Removed legacy frontend files found in wheel: {sorted(removed_frontend)}"

    required_frontend = {
        "polymd/web/static/css/fonts.css",
        "polymd/web/static/css/tokens.css",
        "polymd/web/static/css/base.css",
        "polymd/web/static/css/layout.css",
        "polymd/web/static/css/components.css",
        "polymd/web/static/css/prose.css",
        "polymd/web/static/css/admin.css",
        "polymd/web/static/css/slide-presenter.css",
        "polymd/web/static/fonts/inter-latin-wght-normal.woff2",
        "polymd/web/static/fonts/newsreader-latin-wght-normal.woff2",
        "polymd/web/static/fonts/jetbrains-mono-latin-wght-normal.woff2",
    }
    missing_frontend = required_frontend - names
    assert not missing_frontend, f"Missing layered frontend assets in wheel: {sorted(missing_frontend)}"


# ---------------------------------------------------------------------------
# build-slides
# ---------------------------------------------------------------------------


def _build_slides_course(course_dir: Path) -> None:
    _write(
        course_dir / "course.yaml",
        """schema_version: "1"
title: "Slides Demo Course"
language: "en"
sessions:
  - id: "s1"
    title: "Declared Outputs"
    slides:
      source: "slides/s1.md"
      html: "dist/s1-deck.html"
      pdf: "dist/s1-deck.pdf"
  - id: "s2"
    title: "Implicit Outputs"
    slides:
      source: "slides/s2.md"
  - id: "s3"
    title: "No Slides"
    lesson: "lessons/s3.md"
""",
    )
    _write(course_dir / "slides/s1.md", "---\nmarp: true\n---\n# S1\n")
    _write(course_dir / "slides/s2.md", "---\nmarp: true\n---\n# S2\n")
    _write(course_dir / "lessons/s3.md", "---\ntitle: L3\n---\n# L3\n")


def test_build_slides_all_uses_marp_and_declared_or_default_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    course_dir = tmp_path / "slides-course"
    _build_slides_course(course_dir)
    calls: list[tuple[list[str], Path | None]] = []

    def fake_resolve() -> list[str]:
        return ["marp"]

    def fake_run(
        args: list[str],
        *,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        calls.append((list(args), cwd))
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(cli_module, "_resolve_marp_command", fake_resolve)
    monkeypatch.setattr(cli_module, "_run_subprocess", fake_run)

    result = runner.invoke(app, ["build-slides", str(course_dir)])

    assert result.exit_code == 0, result.output
    assert len(calls) == 4
    root = course_dir.resolve()
    assert calls[0] == (
        [
            "marp",
            "--allow-local-files",
            "--html",
            str(root / "slides/s1.md"),
            "-o",
            str(root / "dist/s1-deck.html"),
        ],
        root,
    )
    assert calls[1] == (
        [
            "marp",
            "--allow-local-files",
            "--pdf",
            str(root / "slides/s1.md"),
            "-o",
            str(root / "dist/s1-deck.pdf"),
        ],
        root,
    )
    assert calls[2] == (
        [
            "marp",
            "--allow-local-files",
            "--html",
            str(root / "slides/s2.md"),
            "-o",
            str(root / "slides/s2.html"),
        ],
        root,
    )
    assert calls[3] == (
        [
            "marp",
            "--allow-local-files",
            "--pdf",
            str(root / "slides/s2.md"),
            "-o",
            str(root / "slides/s2.pdf"),
        ],
        root,
    )
    assert (root / "dist").is_dir()


@pytest.mark.parametrize("fmt", ["html", "pdf"])
def test_build_slides_filters_format_and_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fmt: str,
) -> None:
    course_dir = tmp_path / "slides-course"
    _build_slides_course(course_dir)
    calls: list[list[str]] = []

    monkeypatch.setattr(cli_module, "_resolve_marp_command", lambda: ["marp"])
    monkeypatch.setattr(
        cli_module,
        "_run_subprocess",
        lambda args, *, cwd=None: (
            calls.append(list(args))
            or subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")
        ),
    )

    result = runner.invoke(
        app,
        ["build-slides", str(course_dir), "--format", fmt, "--session", "s1"],
    )

    assert result.exit_code == 0, result.output
    assert len(calls) == 1
    assert "--allow-local-files" in calls[0]
    assert f"--{fmt}" in calls[0]
    assert str(course_dir.resolve() / f"dist/s1-deck.{fmt}") in calls[0]


def test_build_slides_rejects_unknown_session_and_invalid_format(tmp_path: Path) -> None:
    course_dir = tmp_path / "slides-course"
    _build_slides_course(course_dir)

    unknown = runner.invoke(app, ["build-slides", str(course_dir), "--session", "nope"])
    assert unknown.exit_code == 1
    assert "nope" in unknown.output

    bad_fmt = runner.invoke(app, ["build-slides", str(course_dir), "--format", "pptx"])
    assert bad_fmt.exit_code == 1
    assert "pptx" in bad_fmt.output


def test_build_slides_prefers_marp_then_falls_back_to_npx(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    course_dir = tmp_path / "slides-course"
    _build_slides_course(course_dir)
    calls: list[list[str]] = []

    def fake_which_both(name: str) -> str | None:
        return {"marp": "/usr/bin/marp", "npx": "/usr/bin/npx"}.get(name)

    def fake_which_npx_only(name: str) -> str | None:
        return "/usr/bin/npx" if name == "npx" else None

    monkeypatch.setattr(
        cli_module,
        "_run_subprocess",
        lambda args, *, cwd=None: (
            calls.append(list(args))
            or subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")
        ),
    )

    monkeypatch.setattr(cli_module.shutil, "which", fake_which_both)
    res_marp = runner.invoke(
        app, ["build-slides", str(course_dir), "--format", "html", "--session", "s2"]
    )
    assert res_marp.exit_code == 0, res_marp.output
    assert calls[-1][0] == "/usr/bin/marp"

    monkeypatch.setattr(cli_module.shutil, "which", fake_which_npx_only)
    res_npx = runner.invoke(
        app, ["build-slides", str(course_dir), "--format", "html", "--session", "s2"]
    )
    assert res_npx.exit_code == 0, res_npx.output
    assert calls[-1][:3] == ["/usr/bin/npx", "--yes", "@marp-team/marp-cli"]
    assert "--allow-local-files" in calls[-1]


def test_build_slides_exits_with_guidance_when_marp_and_npx_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    course_dir = tmp_path / "slides-course"
    _build_slides_course(course_dir)
    monkeypatch.setattr(cli_module.shutil, "which", lambda _name: None)

    result = runner.invoke(app, ["build-slides", str(course_dir)])

    assert result.exit_code == 1
    assert "marp" in result.output.lower()
    assert "npx" in result.output.lower()
    assert ".forgejo/workflows/build-slides.yml" in result.output
    assert ".github/workflows/build-slides.yml" in result.output
    assert "Traceback" not in result.output


def test_build_slides_handles_nonzero_marp_exit_and_missing_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    course_dir = tmp_path / "slides-course"
    _build_slides_course(course_dir)
    monkeypatch.setattr(cli_module, "_resolve_marp_command", lambda: ["marp"])
    monkeypatch.setattr(
        cli_module,
        "_run_subprocess",
        lambda args, *, cwd=None: subprocess.CompletedProcess(
            args=args, returncode=2, stdout="", stderr="Chromium failed to launch"
        ),
    )

    fail_res = runner.invoke(app, ["build-slides", str(course_dir), "--session", "s1"])
    assert fail_res.exit_code == 1
    assert "Chromium failed to launch" in fail_res.output
    assert "code 2" in fail_res.output

    (course_dir / "slides/s1.md").unlink()
    missing_res = runner.invoke(app, ["build-slides", str(course_dir), "--session", "s1"])
    assert missing_res.exit_code == 1
    assert "missing_file" in missing_res.output


def test_build_slides_default_runner_uses_shell_false(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_popen_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured["args"] = args
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(args=args[0], returncode=0, stdout="", stderr="")

    monkeypatch.setattr(cli_module.subprocess, "run", fake_popen_run)
    proc = cli_module._run_subprocess(["marp", "--allow-local-files"], cwd=tmp_path)

    assert proc.returncode == 0
    assert captured["kwargs"]["shell"] is False
    assert captured["kwargs"]["cwd"] == tmp_path


# ---------------------------------------------------------------------------
# serve
# ---------------------------------------------------------------------------


def test_serve_course_synthesizes_single_course_config_and_forwards_options(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    course_dir = tmp_path / "Cours Ingénierie 101!"
    _build_full_valid_course(course_dir)
    captured: dict[str, Any] = {}

    def fake_run_server(
        fastapi_app: Any,
        *,
        host: str,
        port: int,
        reload: bool,
    ) -> None:
        captured["app"] = fastapi_app
        captured["host"] = host
        captured["port"] = port
        captured["reload"] = reload

    monkeypatch.setattr(cli_module, "_run_server", fake_run_server)

    result = runner.invoke(
        app,
        [
            "serve",
            "--course",
            str(course_dir),
            "--host",
            "127.0.0.1",
            "--port",
            "9001",
            "--reload",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 9001
    assert captured["reload"] is True
    cfg = captured["app"].state.polymd.config
    assert cfg.platform.sync_on_startup is False
    assert len(cfg.courses) == 1
    entry = cfg.courses[0]
    assert entry.slug == "cours-ingenierie-101"
    assert entry.listed is True
    assert entry.access.mode == "public"
    assert entry.source.type == "local"
    assert entry.source.resolved_path == course_dir.resolve()


def test_run_server_warns_and_disables_reload_for_app_instance(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import uvicorn
    from fastapi import FastAPI

    recorded: dict[str, object] = {}

    def fake_uvicorn_run(app_obj: object, **kwargs: object) -> None:
        recorded["app"] = app_obj
        recorded.update(kwargs)

    monkeypatch.setattr(uvicorn, "run", fake_uvicorn_run)
    dummy_app = FastAPI()
    cli_module._run_server(dummy_app, host="127.0.0.1", port=8000, reload=True)

    captured_io = capsys.readouterr()
    assert "--reload" in captured_io.err
    assert recorded["app"] is dummy_app
    assert recorded["host"] == "127.0.0.1"
    assert recorded["port"] == 8000
    assert recorded["reload"] is False


def test_serve_config_uses_settings_defaults_and_env_overrides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    course_dir = tmp_path / "demo"
    _build_full_valid_course(course_dir)
    config_file = tmp_path / "polymd.yaml"
    _write(
        config_file,
        f"""platform:
  title: "Multi Course Portal"
  data_dir: "{(tmp_path / 'data').as_posix()}"
  sync_on_startup: false
courses:
  - slug: "demo"
    source:
      type: "local"
      path: "{course_dir.as_posix()}"
""",
    )
    captured: dict[str, Any] = {}

    def fake_run_server(
        fastapi_app: Any,
        *,
        host: str,
        port: int,
        reload: bool,
    ) -> None:
        captured["app"] = fastapi_app
        captured["host"] = host
        captured["port"] = port
        captured["reload"] = reload

    monkeypatch.setattr(cli_module, "_run_server", fake_run_server)
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.delenv("POLYMD_CONFIG", raising=False)

    res_default = runner.invoke(app, ["serve", "-c", str(config_file)])
    assert res_default.exit_code == 0, res_default.output
    assert captured["host"] == "0.0.0.0"
    assert captured["port"] == 8000
    assert captured["reload"] is False
    assert captured["app"].state.polymd.config.platform.title == "Multi Course Portal"

    monkeypatch.setenv("HOST", "127.0.0.1")
    monkeypatch.setenv("PORT", "8123")
    monkeypatch.setenv("POLYMD_CONFIG", str(config_file))
    res_env = runner.invoke(app, ["serve"])
    assert res_env.exit_code == 0, res_env.output
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 8123


def test_serve_rejects_conflicting_and_missing_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    course_dir = tmp_path / "demo"
    _build_full_valid_course(course_dir)
    config_file = tmp_path / "polymd.yaml"
    _write(config_file, "platform:\n  title: Test\ncourses: []\n")

    both = runner.invoke(
        app, ["serve", "--config", str(config_file), "--course", str(course_dir)]
    )
    assert both.exit_code == 1
    assert "--config" in both.output and "--course" in both.output

    missing_cfg = runner.invoke(app, ["serve", "--config", str(tmp_path / "missing.yaml")])
    assert missing_cfg.exit_code == 1

    missing_course = runner.invoke(app, ["serve", "--course", str(tmp_path / "missing-dir")])
    assert missing_course.exit_code == 1

    empty_course = tmp_path / "empty-dir"
    empty_course.mkdir()
    no_manifest = runner.invoke(app, ["serve", "--course", str(empty_course)])
    assert no_manifest.exit_code == 1
    assert "course.yaml" in no_manifest.output


def test_serve_handles_production_secret_guard_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    course_dir = tmp_path / "prod-demo"
    _build_full_valid_course(course_dir)
    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("POLYMD_ADMIN_KEY", raising=False)
    monkeypatch.delenv("AUTH_SECRET_KEY", raising=False)

    result = runner.invoke(app, ["serve", "--course", str(course_dir)])

    assert result.exit_code == 1
    assert "Traceback" not in result.output


def test_serve_course_handles_punctuation_only_dir_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    course_dir = tmp_path / "---"
    _build_full_valid_course(course_dir)
    captured: dict[str, Any] = {}

    def fake_run_server(
        fastapi_app: Any,
        *,
        host: str,
        port: int,
        reload: bool,
    ) -> None:
        captured["app"] = fastapi_app

    monkeypatch.setattr(cli_module, "_run_server", fake_run_server)

    result = runner.invoke(app, ["serve", "--course", str(course_dir)])

    assert result.exit_code == 0, result.output
    assert captured["app"].state.polymd.config.courses[0].slug == "course"


def test_serve_course_rejects_path_traversal_check_on_build_slides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    course_dir = tmp_path / "escape"
    _write(
        course_dir / "course.yaml",
        """schema_version: "1"
title: "Escape"
sessions:
  - id: "s1"
    title: "S1"
    slides:
      source: "slides/s1.md"
      html: "../escape.html"
""",
    )
    _write(course_dir / "slides/s1.md", "---\nmarp: true\n---\n# S1\n")
    monkeypatch.setattr(cli_module, "_resolve_marp_command", lambda: ["marp"])

    result = runner.invoke(app, ["build-slides", str(course_dir)])
    assert result.exit_code == 1
    assert "invalid_course_manifest" in result.output or "path_traversal" in result.output


# ---------------------------------------------------------------------------
# serve .env loading
# ---------------------------------------------------------------------------


def _snapshot_environ() -> dict[str, str]:
    import os

    return dict(os.environ)


def _restore_environ(snapshot: dict[str, str]) -> None:
    import os

    for key in list(os.environ):
        if key not in snapshot:
            del os.environ[key]
    os.environ.update(snapshot)


def _make_local_config(config_file: Path, course_dir: Path, data_dir: Path) -> None:
    _write(
        config_file,
        f"""platform:
  title: "Env Test Portal"
  data_dir: "{data_dir.as_posix()}"
  sync_on_startup: false
courses:
  - slug: "demo"
    source:
      type: "local"
      path: "{course_dir.as_posix()}"
    access:
      mode: "public"
      teacher_password_env: "DEMO_TEACHER_KEY"
""",
    )


def test_serve_loads_dotenv_from_cwd_for_settings_and_course_secrets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from polymd.config import resolve_env_secret

    course_dir = tmp_path / "demo"
    _build_full_valid_course(course_dir)
    config_file = tmp_path / "polymd.yaml"
    _make_local_config(config_file, course_dir, tmp_path / "data")
    _write(
        tmp_path / ".env",
        "\n".join(
            [
                f"POLYMD_CONFIG={config_file.as_posix()}",
                "POLYMD_ADMIN_KEY=dotenv-admin-secret",
                "HOST=127.0.0.1",
                "PORT=8456",
                "DEMO_TEACHER_KEY=dotenv-teacher-secret",
                "",
            ]
        ),
    )

    captured: dict[str, Any] = {}

    def fake_run_server(
        fastapi_app: Any,
        *,
        host: str,
        port: int,
        reload: bool,
    ) -> None:
        captured["app"] = fastapi_app
        captured["host"] = host
        captured["port"] = port
        captured["teacher_secret"] = resolve_env_secret("DEMO_TEACHER_KEY")

    snapshot = _snapshot_environ()
    try:
        for var in ("POLYMD_CONFIG", "POLYMD_ADMIN_KEY", "HOST", "PORT", "DEMO_TEACHER_KEY"):
            monkeypatch.delenv(var, raising=False)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(cli_module, "_run_server", fake_run_server)

        result = runner.invoke(app, ["serve"])

        assert result.exit_code == 0, result.output
        assert captured["host"] == "127.0.0.1"
        assert captured["port"] == 8456
        assert captured["app"].state.polymd.settings.polymd_admin_key == "dotenv-admin-secret"
        assert captured["teacher_secret"] == "dotenv-teacher-secret"
    finally:
        _restore_environ(snapshot)


def test_serve_process_env_and_cli_flags_override_dotenv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    course_dir = tmp_path / "demo"
    _build_full_valid_course(course_dir)
    env_config = tmp_path / "env-config.yaml"
    cli_config = tmp_path / "cli-config.yaml"
    _make_local_config(env_config, course_dir, tmp_path / "data-env")
    _make_local_config(cli_config, course_dir, tmp_path / "data-cli")
    _write(
        tmp_path / ".env",
        "\n".join(
            [
                f"POLYMD_CONFIG={env_config.as_posix()}",
                "POLYMD_ADMIN_KEY=from-dotenv",
                "HOST=127.0.0.2",
                "PORT=8222",
                "",
            ]
        ),
    )

    captured: dict[str, Any] = {}

    def fake_run_server(
        fastapi_app: Any,
        *,
        host: str,
        port: int,
        reload: bool,
    ) -> None:
        captured["app"] = fastapi_app
        captured["host"] = host
        captured["port"] = port

    snapshot = _snapshot_environ()
    try:
        monkeypatch.setenv("POLYMD_ADMIN_KEY", "from-process-env")
        monkeypatch.delenv("HOST", raising=False)
        monkeypatch.delenv("PORT", raising=False)
        monkeypatch.delenv("POLYMD_CONFIG", raising=False)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(cli_module, "_run_server", fake_run_server)

        result = runner.invoke(
            app,
            ["serve", "--config", str(cli_config), "--host", "127.0.0.1", "--port", "8333"],
        )

        assert result.exit_code == 0, result.output
        assert captured["host"] == "127.0.0.1"
        assert captured["port"] == 8333
        assert captured["app"].state.polymd.settings.polymd_admin_key == "from-process-env"
    finally:
        _restore_environ(snapshot)


def test_serve_config_dir_dotenv_precedes_cwd_dotenv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from polymd.config import resolve_env_secret

    cwd_dir = tmp_path / "cwd"
    cfg_dir = tmp_path / "cfg"
    course_dir = tmp_path / "demo"
    _build_full_valid_course(course_dir)
    config_file = cfg_dir / "polymd.yaml"
    _make_local_config(config_file, course_dir, tmp_path / "data")

    _write(
        cfg_dir / ".env",
        "POLYMD_ADMIN_KEY=from-config-dir\nHOST=127.0.0.3\n",
    )
    _write(
        cwd_dir / ".env",
        (
            "POLYMD_ADMIN_KEY=from-cwd-dir\n"
            "HOST=127.0.0.4\n"
            "PORT=8444\n"
            "DEMO_TEACHER_KEY=teacher-from-cwd\n"
        ),
    )

    captured: dict[str, Any] = {}

    def fake_run_server(
        fastapi_app: Any,
        *,
        host: str,
        port: int,
        reload: bool,
    ) -> None:
        captured["app"] = fastapi_app
        captured["host"] = host
        captured["port"] = port
        captured["teacher_secret"] = resolve_env_secret("DEMO_TEACHER_KEY")

    snapshot = _snapshot_environ()
    try:
        monkeypatch.setenv("DEMO_TEACHER_KEY", "teacher-from-process")
        monkeypatch.delenv("POLYMD_ADMIN_KEY", raising=False)
        monkeypatch.delenv("HOST", raising=False)
        monkeypatch.delenv("PORT", raising=False)
        monkeypatch.chdir(cwd_dir)
        monkeypatch.setattr(cli_module, "_run_server", fake_run_server)

        result = runner.invoke(app, ["serve", "--config", str(config_file)])

        assert result.exit_code == 0, result.output
        assert captured["app"].state.polymd.settings.polymd_admin_key == "from-config-dir"
        assert captured["host"] == "127.0.0.3"
        assert captured["port"] == 8444
        assert captured["teacher_secret"] == "teacher-from-process"
    finally:
        _restore_environ(snapshot)


def test_serve_course_does_not_load_dotenv_inside_course_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cwd_dir = tmp_path / "cwd"
    course_dir = tmp_path / "demo-course"
    _build_full_valid_course(course_dir)
    _write(
        course_dir / ".env",
        "POLYMD_ADMIN_KEY=from-untrusted-course\nPORT=8999\n",
    )
    _write(cwd_dir / ".env", "POLYMD_ADMIN_KEY=from-cwd\n")

    captured: dict[str, Any] = {}

    def fake_run_server(
        fastapi_app: Any,
        *,
        host: str,
        port: int,
        reload: bool,
    ) -> None:
        captured["app"] = fastapi_app
        captured["port"] = port

    snapshot = _snapshot_environ()
    try:
        monkeypatch.delenv("POLYMD_ADMIN_KEY", raising=False)
        monkeypatch.delenv("PORT", raising=False)
        monkeypatch.chdir(cwd_dir)
        monkeypatch.setattr(cli_module, "_run_server", fake_run_server)

        result = runner.invoke(app, ["serve", "--course", str(course_dir)])

        assert result.exit_code == 0, result.output
        assert captured["app"].state.polymd.settings.polymd_admin_key == "from-cwd"
        assert captured["port"] == 8000
    finally:
        _restore_environ(snapshot)


def test_serve_handles_missing_dotenv_and_dotenv_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cwd_missing = tmp_path / "empty-cwd"
    cwd_missing.mkdir()
    cwd_dir_env = tmp_path / "dir-env-cwd"
    (cwd_dir_env / ".env").mkdir(parents=True)
    course_dir = tmp_path / "demo"
    _build_full_valid_course(course_dir)

    captured: list[Any] = []

    def fake_run_server(
        fastapi_app: Any,
        *,
        host: str,
        port: int,
        reload: bool,
    ) -> None:
        captured.append(fastapi_app)

    snapshot = _snapshot_environ()
    try:
        monkeypatch.setattr(cli_module, "_run_server", fake_run_server)

        monkeypatch.chdir(cwd_missing)
        res_missing = runner.invoke(app, ["serve", "--course", str(course_dir)])
        assert res_missing.exit_code == 0, res_missing.output

        monkeypatch.chdir(cwd_dir_env)
        res_dir = runner.invoke(app, ["serve", "--course", str(course_dir)])
        assert res_dir.exit_code == 0, res_dir.output
        assert len(captured) == 2
    finally:
        _restore_environ(snapshot)
