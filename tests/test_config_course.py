"""Tests for course.yaml Pydantic v2 schemas and Course Manifest loader."""

from __future__ import annotations

from pathlib import Path

import pytest

from polymd.config import (
    ConfigFileNotFoundError,
    ConfigParseError,
    ConfigValidationError,
    load_course_manifest,
)

ANNOTATED_COURSE_EXAMPLE = """\
schema_version: "1"

title: "Introduction to Python Engineering"
code: "CS-101"
subtitle: "From fundamentals to tested packages"
description: >
  A hands-on 6-hour course covering modern Python tooling, testing,
  documentation, and clean architecture.
organization: "Open Engineering Department"
duration: "6h"
language: "en"
repo_url: "https://git.example.org/org/intro-python"

theme:
  accent: "#1e3a8a"

defaults:
  first_session_open: true
  unlock_all: false

sessions:
  - id: "s1"
    label: "Session 1"
    title: "Tooling, Types, and Project Layout"
    subtitle: "uv, pyproject.toml, ruff, mypy"
    duration: "2h"
    lesson: "lessons/01_tooling.md"
    slides:
      source: "slides/session_01.md"
      html: "slides/session_01.html"
      pdf: "slides/session_01.pdf"
    lab: "labs/01_tooling_lab.md"
    quiz: "assessments/session_01_quiz.md"
    solution: "solutions/session_01_solution.md"

  - id: "bonus-cli"
    label: "Bonus"
    title: "Building CLI Tools"
    subtitle: "Typer, Rich, and packaging"
    duration: "1h30"
    lesson: "lessons/bonus_cli.md"
    solution: "solutions/bonus_cli_solution.md"

resources:
  pages:
    - id: "cheatsheet"
      title: "Quick Reference Cheatsheet"
      description: "Essential commands and patterns at a glance."
      file: "docs/cheatsheet.md"
  collections:
    - id: "references"
      title: "Reference Library"
      description: "Searchable catalog of domain notes and specifications."
      dir: "data/references"
      category_label: "Category"

assessments:
  rubric: "assessments/rubric.md"
  peer_review: "assessments/peer_review.md"
  final_exam: "assessments/final_exam.md"
  reports:
    dir: "evaluations/2026"
    title: "Cohort 2026 Evaluation Reports"
"""


class TestLoadCourseManifestHappyPath:
    def test_parses_annotated_spec_example(self, tmp_path: Path) -> None:
        course_dir = tmp_path / "intro-python"
        course_dir.mkdir()
        (course_dir / "course.yaml").write_text(ANNOTATED_COURSE_EXAMPLE, encoding="utf-8")

        manifest = load_course_manifest(course_dir)

        assert manifest.schema_version == "1"
        assert manifest.title == "Introduction to Python Engineering"
        assert manifest.code == "CS-101"
        assert manifest.subtitle == "From fundamentals to tested packages"
        assert "modern Python tooling" in manifest.description
        assert manifest.organization == "Open Engineering Department"
        assert manifest.duration == "6h"
        assert manifest.language == "en"
        assert manifest.repo_url == "https://git.example.org/org/intro-python"
        assert manifest.theme.accent == "#1e3a8a"
        assert manifest.theme.accent_dark is None
        assert manifest.theme.mode == "auto"
        assert manifest.theme.logo is None
        assert manifest.theme.favicon is None
        assert manifest.theme.font == "editorial"
        assert manifest.layout.sidebar_collapsed is False
        assert manifest.layout.show_toc is True
        assert manifest.layout.show_durations is True
        assert manifest.layout.default_tab is None
        assert manifest.layout.content_width == "standard"
        assert manifest.defaults.first_session_open is True
        assert manifest.defaults.unlock_all is False

        assert len(manifest.sessions) == 2
        s1 = manifest.get_session("s1")
        assert s1 is not None
        assert s1.label == "Session 1"
        assert s1.title == "Tooling, Types, and Project Layout"
        assert s1.subtitle == "uv, pyproject.toml, ruff, mypy"
        assert s1.duration == "2h"
        assert s1.lesson == "lessons/01_tooling.md"
        assert s1.slides is not None
        assert s1.slides.source == "slides/session_01.md"
        assert s1.slides.html == "slides/session_01.html"
        assert s1.slides.pdf == "slides/session_01.pdf"
        assert s1.lab == "labs/01_tooling_lab.md"
        assert s1.quiz == "assessments/session_01_quiz.md"
        assert s1.solution == "solutions/session_01_solution.md"
        assert s1.configured_content_types() == (
            "lesson",
            "slides",
            "lab",
            "quiz",
            "solution",
        )

        bonus = manifest.get_session("bonus-cli")
        assert bonus is not None
        assert bonus.configured_content_types() == ("lesson", "solution")
        assert manifest.get_session("missing") is None

        assert manifest.has_resources() is True
        assert manifest.resources is not None
        assert len(manifest.resources.pages) == 1
        assert manifest.resources.pages[0].id == "cheatsheet"
        assert manifest.resources.pages[0].file == "docs/cheatsheet.md"
        assert len(manifest.resources.collections) == 1
        assert manifest.resources.collections[0].id == "references"
        assert manifest.resources.collections[0].dir == "data/references"
        assert manifest.resources.collections[0].category_label == "Category"

        assert manifest.has_assessments() is True
        assert manifest.assessments is not None
        assert manifest.assessments.rubric == "assessments/rubric.md"
        assert manifest.assessments.peer_review == "assessments/peer_review.md"
        assert manifest.assessments.final_exam == "assessments/final_exam.md"
        assert manifest.assessments.reports is not None
        assert manifest.assessments.reports.dir == "evaluations/2026"
        assert manifest.assessments.reports.title == "Cohort 2026 Evaluation Reports"

    def test_minimal_manifest_applies_expected_defaults(self, tmp_path: Path) -> None:
        course_dir = tmp_path / "minimal"
        course_dir.mkdir()
        (course_dir / "course.yaml").write_text('title: "Minimal Course"\n', encoding="utf-8")

        manifest = load_course_manifest(course_dir)

        assert manifest.schema_version == "1"
        assert manifest.title == "Minimal Course"
        assert manifest.code == ""
        assert manifest.subtitle == ""
        assert manifest.description == ""
        assert manifest.organization == ""
        assert manifest.duration == ""
        assert manifest.language == "en"
        assert manifest.repo_url is None
        assert manifest.theme.accent == "#1e3a8a"
        assert manifest.theme.accent_dark is None
        assert manifest.theme.mode == "auto"
        assert manifest.theme.logo is None
        assert manifest.theme.favicon is None
        assert manifest.theme.font == "editorial"
        assert manifest.layout.sidebar_collapsed is False
        assert manifest.layout.show_toc is True
        assert manifest.layout.show_durations is True
        assert manifest.layout.default_tab is None
        assert manifest.layout.content_width == "standard"
        assert manifest.defaults.first_session_open is True
        assert manifest.defaults.unlock_all is False
        assert manifest.sessions == []
        assert manifest.resources is None
        assert manifest.assessments is None
        assert manifest.has_resources() is False
        assert manifest.has_assessments() is False

    def test_accepts_direct_yaml_and_yml_paths_and_french_language(self, tmp_path: Path) -> None:
        yml_file = tmp_path / "custom.yml"
        yml_file.write_text(
            """\
title: "Cours FR"
language: "fr"
sessions:
  - id: "s_1"
    title: "Séance inaugurale"
    slides: {}
""",
            encoding="utf-8",
        )

        manifest = load_course_manifest(yml_file)

        assert manifest.language == "fr"
        assert manifest.sessions[0].subtitle == ""
        assert manifest.sessions[0].duration == ""
        assert manifest.sessions[0].configured_content_types() == ()

    def test_has_resources_and_has_assessments_false_for_empty_containers(
        self, tmp_path: Path
    ) -> None:
        course_file = tmp_path / "course.yaml"
        course_file.write_text(
            """\
title: "Empty Optional Sections"
resources:
  pages: []
  collections: []
assessments: {}
""",
            encoding="utf-8",
        )

        manifest = load_course_manifest(course_file)

        assert manifest.has_resources() is False
        assert manifest.has_assessments() is False

    def test_parses_v020_theme_and_layout_options(self, tmp_path: Path) -> None:
        course_file = tmp_path / "course.yaml"
        course_file.write_text(
            """\
schema_version: "1"
title: "Themed Course"
theme:
  accent: "#2d5a3f"
  accent_dark: "#6ee7b7"
  mode: "dark"
  logo: "assets\\\\logo.svg"
  favicon: "assets\\\\favicon.svg"
  font: "serif"
layout:
  sidebar_collapsed: true
  show_toc: false
  show_durations: false
  default_tab: "lab"
  content_width: "wide"
""",
            encoding="utf-8",
        )

        manifest = load_course_manifest(course_file)

        assert manifest.theme.accent == "#2d5a3f"
        assert manifest.theme.accent_dark == "#6ee7b7"
        assert manifest.theme.mode == "dark"
        assert manifest.theme.logo == "assets/logo.svg"
        assert manifest.theme.favicon == "assets/favicon.svg"
        assert manifest.theme.font == "serif"
        assert manifest.layout.sidebar_collapsed is True
        assert manifest.layout.show_toc is False
        assert manifest.layout.show_durations is False
        assert manifest.layout.default_tab == "lab"
        assert manifest.layout.content_width == "wide"


class TestLoadCourseManifestErrors:
    def test_raises_file_not_found_for_missing_dir_or_yaml(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigFileNotFoundError):
            load_course_manifest(tmp_path / "nonexistent-course")
        with pytest.raises(ConfigFileNotFoundError):
            load_course_manifest(tmp_path / "missing.yaml")

    def test_raises_parse_error_for_malformed_yaml(self, tmp_path: Path) -> None:
        course_dir = tmp_path / "bad-yaml"
        course_dir.mkdir()
        (course_dir / "course.yaml").write_text("title: [unclosed\n", encoding="utf-8")

        with pytest.raises(ConfigParseError):
            load_course_manifest(course_dir)

    @pytest.mark.parametrize("content", ["", "- item\n", "plain string\n"])
    def test_raises_parse_error_for_non_mapping_root(self, tmp_path: Path, content: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(content, encoding="utf-8")

        with pytest.raises(ConfigParseError):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize("version", ['"2"', "1", '"0"', '""'])
    def test_rejects_unsupported_schema_version(self, tmp_path: Path, version: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            f'schema_version: {version}\ntitle: "Bad Version"\n',
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize("lang", ["es", "de", "english", ""])
    def test_rejects_unsupported_language(self, tmp_path: Path, lang: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            f'title: "Bad Lang"\nlanguage: "{lang}"\n',
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    def test_rejects_blank_titles(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text('title: "   "\n', encoding="utf-8")
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

        manifest_file.write_text(
            """\
title: "Course"
sessions:
  - id: "s1"
    title: "  "
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)


class TestIdsAndThemeValidation:
    @pytest.mark.parametrize(
        "bad_id",
        ["", "Session1", "has space", "a/b", "é-id", "../s1", "s1\n"],
    )
    def test_rejects_invalid_session_id(self, tmp_path: Path, bad_id: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        escaped_id = bad_id.replace("\n", "\\n")
        manifest_file.write_text(
            f"""\
title: "Course"
sessions:
  - id: "{escaped_id}"
    title: "Bad"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    def test_rejects_duplicate_session_ids(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            """\
title: "Course"
sessions:
  - id: "s1"
    title: "First"
  - id: "s1"
    title: "Duplicate"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError, match="s1"):
            load_course_manifest(manifest_file)

    def test_rejects_duplicate_resource_page_ids(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            """\
title: "Course"
resources:
  pages:
    - id: "guide"
      title: "Guide 1"
      file: "docs/guide1.md"
    - id: "guide"
      title: "Guide 2"
      file: "docs/guide2.md"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError, match="guide"):
            load_course_manifest(manifest_file)

    def test_rejects_duplicate_collection_ids(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            """\
title: "Course"
resources:
  collections:
    - id: "refs"
      title: "Refs 1"
      dir: "data/refs1"
    - id: "refs"
      title: "Refs 2"
      dir: "data/refs2"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError, match="refs"):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize(
        "bad_url",
        [
            "javascript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "file:///etc/passwd",
            "ftp://example.com/repo",
            "https://",
            "not-a-url",
            "   ",
        ],
    )
    def test_rejects_invalid_repo_url_scheme(self, tmp_path: Path, bad_url: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            f'title: "Course"\nrepo_url: "{bad_url}"\n',
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError, match="repo_url"):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize(
        "good_url",
        [
            "https://git.example.org/org/course-repo",
            "http://localhost:3000/org/course-repo",
        ],
    )
    def test_accepts_http_and_https_repo_url(self, tmp_path: Path, good_url: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            f'title: "Course"\nrepo_url: "{good_url}"\n',
            encoding="utf-8",
        )
        manifest = load_course_manifest(manifest_file)
        assert manifest.repo_url == good_url

    def test_allows_same_id_across_page_and_collection(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            """\
title: "Course"
resources:
  pages:
    - id: "glossary"
      title: "Glossary Page"
      file: "docs/glossary.md"
  collections:
    - id: "glossary"
      title: "Glossary Items"
      dir: "data/glossary"
""",
            encoding="utf-8",
        )

        manifest = load_course_manifest(manifest_file)
        assert manifest.resources is not None
        assert manifest.resources.pages[0].id == "glossary"
        assert manifest.resources.collections[0].id == "glossary"

    @pytest.mark.parametrize("bad_id", ["", "BadID", "has space", "a/b"])
    def test_rejects_invalid_resource_ids(self, tmp_path: Path, bad_id: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            f"""\
title: "Course"
resources:
  pages:
    - id: "{bad_id}"
      title: "Page"
      file: "docs/p.md"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

        manifest_file.write_text(
            f"""\
title: "Course"
resources:
  collections:
    - id: "{bad_id}"
      title: "Coll"
      dir: "data/c"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize(
        "bad_color",
        ["", "1e3a8a", "#fff", "#1e3a8", "#1e3a8aff", "#gggggg", "blue", "#1e3a8a\n"],
    )
    def test_rejects_invalid_theme_accent_hex(self, tmp_path: Path, bad_color: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        escaped = bad_color.replace("\n", "\\n")
        manifest_file.write_text(
            f"""\
title: "Course"
theme:
  accent: "{escaped}"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize("good_color", ["#000000", "#FFFFFF", "#1e3a8A", "#a1B2c3"])
    def test_accepts_valid_6_digit_hex_colors(self, tmp_path: Path, good_color: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            f"""\
title: "Course"
theme:
  accent: "{good_color}"
""",
            encoding="utf-8",
        )

        manifest = load_course_manifest(manifest_file)
        assert manifest.theme.accent == good_color

    @pytest.mark.parametrize(
        "bad_color",
        ["", "60a5fa", "#fff", "#60a5f", "#60a5faff", "#zzzzzz", "blue"],
    )
    def test_rejects_invalid_theme_accent_dark_hex(self, tmp_path: Path, bad_color: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            f"""\
title: "Course"
theme:
  accent_dark: "{bad_color}"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize("bad_mode", ["system", "sepia", ""])
    def test_rejects_invalid_theme_mode(self, tmp_path: Path, bad_mode: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            f"""\
title: "Course"
theme:
  mode: "{bad_mode}"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize("bad_font", ["mono", "comic-sans", ""])
    def test_rejects_invalid_theme_font(self, tmp_path: Path, bad_font: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            f"""\
title: "Course"
theme:
  font: "{bad_font}"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    def test_rejects_custom_css_referencing_adr_0008(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            """\
title: "Course"
theme:
  custom_css: "assets/override.css"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError, match=r"(?s)custom_css.*ADR-0008"):
            load_course_manifest(manifest_file)

    def test_rejects_extra_theme_keys_referencing_adr_0008(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            """\
title: "Course"
theme:
  custom_js: "assets/hack.js"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError, match=r"(?s)custom_js.*ADR-0008"):
            load_course_manifest(manifest_file)

    def test_rejects_removed_sessions_view_referencing_adr_0008(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            """\
title: "Course"
layout:
  sessions_view: "timeline"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError, match=r"(?s)sessions_view.*ADR-0008"):
            load_course_manifest(manifest_file)

    def test_rejects_extra_layout_keys_referencing_adr_0008(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            """\
title: "Course"
layout:
  unknown_layout_option: true
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError, match=r"(?s)unknown_layout_option.*ADR-0008"):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize("field_name", ["default_tab", "content_width"])
    def test_rejects_invalid_layout_enums(self, tmp_path: Path, field_name: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            f"""\
title: "Course"
layout:
  {field_name}: "invalid_value"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize("field_name", ["logo", "favicon"])
    @pytest.mark.parametrize(
        "bad_path",
        [
            "../escape.svg",
            "assets/../../escape.png",
            "/etc/logo.svg",
            "C:\\logo.png",
            "\\\\server\\share\\logo.svg",
            ".",
            "",
            "   ",
        ],
    )
    def test_rejects_bad_theme_asset_paths(
        self, tmp_path: Path, field_name: str, bad_path: str
    ) -> None:
        manifest_file = tmp_path / "course.yaml"
        escaped = bad_path.replace("\\", "\\\\")
        manifest_file.write_text(
            f"""\
title: "Course"
theme:
  {field_name}: "{escaped}"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    def test_rejects_null_byte_in_theme_asset_path(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            """\
title: "Course"
theme:
  logo: "assets/logo\\u0000.svg"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)


class TestRelativePathValidation:
    BAD_PATHS = (
        "../secret.md",
        "lessons/../../etc/passwd",
        "/etc/passwd",
        "C:\\Windows\\System32\\cmd.exe",
        "\\\\server\\share\\file.md",
        "",
        "   ",
    )

    @pytest.mark.parametrize("field_name", ["lesson", "lab", "quiz", "solution"])
    @pytest.mark.parametrize("bad_path", BAD_PATHS)
    def test_rejects_bad_session_content_paths(
        self, tmp_path: Path, field_name: str, bad_path: str
    ) -> None:
        manifest_file = tmp_path / "course.yaml"
        escaped = bad_path.replace("\\", "\\\\")
        manifest_file.write_text(
            f"""\
title: "Course"
sessions:
  - id: "s1"
    title: "S1"
    {field_name}: "{escaped}"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize("field_name", ["source", "html", "pdf"])
    @pytest.mark.parametrize("bad_path", BAD_PATHS)
    def test_rejects_bad_slides_paths(
        self, tmp_path: Path, field_name: str, bad_path: str
    ) -> None:
        manifest_file = tmp_path / "course.yaml"
        escaped = bad_path.replace("\\", "\\\\")
        manifest_file.write_text(
            f"""\
title: "Course"
sessions:
  - id: "s1"
    title: "S1"
    slides:
      {field_name}: "{escaped}"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize("bad_path", BAD_PATHS)
    def test_rejects_bad_resource_paths(self, tmp_path: Path, bad_path: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        escaped = bad_path.replace("\\", "\\\\")

        manifest_file.write_text(
            f"""\
title: "Course"
resources:
  pages:
    - id: "p1"
      title: "Page"
      file: "{escaped}"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

        manifest_file.write_text(
            f"""\
title: "Course"
resources:
  collections:
    - id: "c1"
      title: "Collection"
      dir: "{escaped}"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize("field_name", ["rubric", "peer_review", "final_exam"])
    @pytest.mark.parametrize("bad_path", BAD_PATHS)
    def test_rejects_bad_assessment_file_paths(
        self, tmp_path: Path, field_name: str, bad_path: str
    ) -> None:
        manifest_file = tmp_path / "course.yaml"
        escaped = bad_path.replace("\\", "\\\\")
        manifest_file.write_text(
            f"""\
title: "Course"
assessments:
  {field_name}: "{escaped}"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    @pytest.mark.parametrize("bad_path", BAD_PATHS)
    def test_rejects_bad_reports_dir_path(self, tmp_path: Path, bad_path: str) -> None:
        manifest_file = tmp_path / "course.yaml"
        escaped = bad_path.replace("\\", "\\\\")
        manifest_file.write_text(
            f"""\
title: "Course"
assessments:
  reports:
    dir: "{escaped}"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_course_manifest(manifest_file)

    def test_normalizes_backslash_separators_in_relative_paths(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "course.yaml"
        manifest_file.write_text(
            """\
title: "Course"
sessions:
  - id: "s1"
    title: "S1"
    lesson: "lessons\\\\01_intro.md"
""",
            encoding="utf-8",
        )

        manifest = load_course_manifest(manifest_file)
        assert manifest.sessions[0].lesson == "lessons/01_intro.md"
