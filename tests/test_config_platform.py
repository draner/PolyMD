"""Tests for polymd.yaml Pydantic v2 schemas and platform config loader."""

from __future__ import annotations

from pathlib import Path

import pytest

from polymd.config.exceptions import (
    ConfigFileNotFoundError,
    ConfigParseError,
    ConfigValidationError,
)
from polymd.config.platform import (
    GitCourseSource,
    LocalCourseSource,
    load_platform_config,
)

ANNOTATED_EXAMPLE = """\
platform:
  title: "PolyMD Course Portal"
  subtitle: "Open & University Engineering Courses"
  default_language: "en"
  data_dir: "./data_persist"
  sync_on_startup: true
  sync_timeout_seconds: 120

courses:
  - slug: "intro-python"
    source:
      type: "git"
      url: "https://git.example.org/org/intro-python.git"
      branch: "main"
      subdir: "."
    listed: true
    access:
      mode: "public"
      teacher_password_env: "INTRO_PY_TEACHER_KEY"
    webhook_secret_env: "INTRO_PY_WEBHOOK_SECRET"

  - slug: "agentic-ai-2026"
    source:
      type: "git"
      url: "https://git.renard.xyz/dranerv/cours-agentique.git"
      branch: "main"
      subdir: "."
      token_env: "AGENTIC_GIT_TOKEN"
    listed: false
    access:
      mode: "password"
      student_password_env: "AGENTIC_STUDENT_PASSWORD"
      demo_password_env: "AGENTIC_DEMO_PASSWORD"
      teacher_password_env: "AGENTIC_TEACHER_KEY"
    webhook_secret_env: "AGENTIC_WEBHOOK_SECRET"

  - slug: "draft-course"
    source:
      type: "local"
      path: "../my-local-course"
    listed: true
    access:
      mode: "public"
"""


class TestLoadPlatformConfigHappyPath:
    def test_parses_annotated_spec_example(self, tmp_path: Path) -> None:
        config_file = tmp_path / "polymd.yaml"
        config_file.write_text(ANNOTATED_EXAMPLE, encoding="utf-8")

        cfg = load_platform_config(config_file)

        assert cfg.platform.title == "PolyMD Course Portal"
        assert cfg.platform.subtitle == "Open & University Engineering Courses"
        assert cfg.platform.default_language == "en"
        assert cfg.platform.data_dir == "./data_persist"
        assert cfg.platform.sync_on_startup is True
        assert cfg.platform.sync_timeout_seconds == 120
        assert len(cfg.courses) == 3

        intro = cfg.get_course("intro-python")
        assert intro is not None
        assert isinstance(intro.source, GitCourseSource)
        assert intro.source.url == "https://git.example.org/org/intro-python.git"
        assert intro.source.branch == "main"
        assert intro.source.subdir == "."
        assert intro.source.token_env is None
        assert intro.source.ssh_key_env is None
        assert intro.listed is True
        assert intro.access.mode == "public"
        assert intro.access.teacher_password_env == "INTRO_PY_TEACHER_KEY"
        assert intro.webhook_secret_env == "INTRO_PY_WEBHOOK_SECRET"

        agentic = cfg.get_course("agentic-ai-2026")
        assert agentic is not None
        assert isinstance(agentic.source, GitCourseSource)
        assert agentic.source.token_env == "AGENTIC_GIT_TOKEN"
        assert agentic.listed is False
        assert agentic.access.mode == "password"
        assert agentic.access.student_password_env == "AGENTIC_STUDENT_PASSWORD"
        assert agentic.access.demo_password_env == "AGENTIC_DEMO_PASSWORD"
        assert agentic.access.teacher_password_env == "AGENTIC_TEACHER_KEY"

        draft = cfg.get_course("draft-course")
        assert draft is not None
        assert isinstance(draft.source, LocalCourseSource)
        assert draft.source.path == "../my-local-course"
        assert draft.source.resolved_path == (tmp_path / "../my-local-course").resolve()

        assert cfg.get_course("nonexistent") is None
        assert [c.slug for c in cfg.listed_courses()] == ["intro-python", "draft-course"]

    def test_minimal_config_applies_expected_defaults(self, tmp_path: Path) -> None:
        config_file = tmp_path / "polymd.yaml"
        config_file.write_text("courses: []\n", encoding="utf-8")

        cfg = load_platform_config(config_file)

        assert cfg.platform.title == "PolyMD"
        assert cfg.platform.subtitle == ""
        assert cfg.platform.default_language == "en"
        assert cfg.platform.data_dir == "./data_persist"
        assert cfg.platform.sync_on_startup is True
        assert cfg.platform.sync_timeout_seconds == 120
        assert cfg.platform.theme.accent == "#1e3a8a"
        assert cfg.platform.theme.accent_dark is None
        assert cfg.platform.theme.mode == "auto"
        assert cfg.platform.theme.logo is None
        assert cfg.platform.theme.favicon is None
        assert cfg.courses == []

    def test_course_entry_defaults_and_french_language(self, tmp_path: Path) -> None:
        config_file = tmp_path / "polymd.yaml"
        config_file.write_text(
            """\
platform:
  default_language: "fr"
courses:
  - slug: "mon-cours"
    source:
      type: "git"
      url: "https://git.example.org/org/mon-cours.git"
""",
            encoding="utf-8",
        )

        cfg = load_platform_config(config_file)
        assert cfg.platform.default_language == "fr"
        course = cfg.get_course("mon-cours")
        assert course is not None
        assert course.listed is True
        assert course.access.mode == "public"
        assert course.access.student_password_env is None
        assert course.webhook_secret_env is None
        assert isinstance(course.source, GitCourseSource)
        assert course.source.branch == "main"
        assert course.source.subdir == "."

    def test_parses_v020_platform_theme(self, tmp_path: Path) -> None:
        config_file = tmp_path / "polymd.yaml"
        config_file.write_text(
            """\
platform:
  title: "Themed Portal"
  theme:
    accent: "#0f766e"
    accent_dark: "#2dd4bf"
    mode: "light"
    logo: "branding\\\\logo.svg"
    favicon: "branding\\\\favicon.ico"
""",
            encoding="utf-8",
        )

        cfg = load_platform_config(config_file)

        assert cfg.platform.theme.accent == "#0f766e"
        assert cfg.platform.theme.accent_dark == "#2dd4bf"
        assert cfg.platform.theme.mode == "light"
        assert cfg.platform.theme.logo == "branding/logo.svg"
        assert cfg.platform.theme.favicon == "branding/favicon.ico"


class TestLoadPlatformConfigErrors:
    def test_raises_file_not_found_for_missing_config(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigFileNotFoundError):
            load_platform_config(tmp_path / "does-not-exist.yaml")

    def test_raises_parse_error_for_malformed_yaml(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text("platform:\n  title: [unclosed\n", encoding="utf-8")

        with pytest.raises(ConfigParseError):
            load_platform_config(cfg_file)

    @pytest.mark.parametrize("content", ["", "- item1\n- item2\n", "just a string\n"])
    def test_raises_parse_error_for_non_mapping_root(self, tmp_path: Path, content: str) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(content, encoding="utf-8")

        with pytest.raises(ConfigParseError):
            load_platform_config(cfg_file)

    @pytest.mark.parametrize(
        "bad_slug",
        [
            "",
            "UpperCase",
            "under_score",
            "-leading-hyphen",
            "trailing-hyphen-",
            "double--hyphen",
            "has space",
            "slug/with/slash",
            "valid-slug\n",
        ],
    )
    def test_rejects_invalid_course_slug(self, tmp_path: Path, bad_slug: str) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        escaped_slug = bad_slug.replace("\n", "\\n")
        cfg_file.write_text(
            f"""\
courses:
  - slug: "{escaped_slug}"
    source:
      type: "local"
      path: "./course"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    def test_rejects_duplicate_course_slugs(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            """\
courses:
  - slug: "same-slug"
    source:
      type: "local"
      path: "./course-a"
  - slug: "same-slug"
    source:
      type: "local"
      path: "./course-b"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError, match="same-slug"):
            load_platform_config(cfg_file)

    @pytest.mark.parametrize("timeout", [0, -10, 4])
    def test_rejects_sync_timeout_below_minimum(self, tmp_path: Path, timeout: int) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            f"""\
platform:
  sync_timeout_seconds: {timeout}
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    @pytest.mark.parametrize("lang", ["es", "de", "english", ""])
    def test_rejects_unsupported_default_language(self, tmp_path: Path, lang: str) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            f"""\
platform:
  default_language: "{lang}"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)


class TestCourseSourceAndAccessValidation:
    def test_git_source_rejects_both_token_and_ssh_key_env(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            """\
courses:
  - slug: "private-course"
    source:
      type: "git"
      url: "https://git.example.org/org/repo.git"
      token_env: "GIT_TOKEN"
      ssh_key_env: "GIT_SSH_KEY"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    def test_git_source_accepts_ssh_key_env_alone(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            """\
courses:
  - slug: "ssh-course"
    source:
      type: "git"
      url: "git@git.example.org:org/repo.git"
      ssh_key_env: "GIT_SSH_KEY"
""",
            encoding="utf-8",
        )

        cfg = load_platform_config(cfg_file)
        course = cfg.get_course("ssh-course")
        assert course is not None
        assert isinstance(course.source, GitCourseSource)
        assert course.source.ssh_key_env == "GIT_SSH_KEY"
        assert course.source.token_env is None

    @pytest.mark.parametrize("bad_subdir", ["../escape", "sub/../../escape", "/abs/dir", ""])
    def test_git_source_rejects_escaping_subdir(self, tmp_path: Path, bad_subdir: str) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            f"""\
courses:
  - slug: "bad-subdir"
    source:
      type: "git"
      url: "https://git.example.org/org/repo.git"
      subdir: "{bad_subdir}"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    @pytest.mark.parametrize("env_field", ["token_env", "ssh_key_env"])
    def test_git_source_rejects_blank_env_names(self, tmp_path: Path, env_field: str) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            f"""\
courses:
  - slug: "blank-env"
    source:
      type: "git"
      url: "https://git.example.org/org/repo.git"
      {env_field}: "   "
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    def test_course_rejects_blank_webhook_secret_env(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            """\
courses:
  - slug: "blank-webhook"
    source:
      type: "local"
      path: "./course"
    webhook_secret_env: "  "
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    def test_local_source_preserves_absolute_path(self, tmp_path: Path) -> None:
        abs_dir = (tmp_path / "abs-course").resolve()
        abs_dir.mkdir()
        cfg_file = tmp_path / "sub" / "polymd.yaml"
        cfg_file.parent.mkdir()
        cfg_file.write_text(
            f"""\
courses:
  - slug: "abs-local"
    source:
      type: "local"
      path: "{abs_dir.as_posix()}"
""",
            encoding="utf-8",
        )

        cfg = load_platform_config(cfg_file)
        course = cfg.get_course("abs-local")
        assert course is not None
        assert isinstance(course.source, LocalCourseSource)
        assert course.source.resolved_path == abs_dir

    def test_password_mode_requires_non_empty_student_password_env(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            """\
courses:
  - slug: "locked"
    source:
      type: "local"
      path: "./course"
    access:
      mode: "password"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    def test_public_mode_accepts_optional_demo_and_teacher_password_env(
        self, tmp_path: Path
    ) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            """\
courses:
  - slug: "open-course"
    source:
      type: "local"
      path: "./course"
    access:
      mode: "public"
      demo_password_env: "OPEN_DEMO_KEY"
      teacher_password_env: "OPEN_TEACHER_KEY"
""",
            encoding="utf-8",
        )

        cfg = load_platform_config(cfg_file)
        course = cfg.get_course("open-course")
        assert course is not None
        assert course.access.mode == "public"
        assert course.access.student_password_env is None
        assert course.access.demo_password_env == "OPEN_DEMO_KEY"
        assert course.access.teacher_password_env == "OPEN_TEACHER_KEY"

    @pytest.mark.parametrize(
        "env_field",
        ["student_password_env", "demo_password_env", "teacher_password_env"],
    )
    def test_access_rejects_blank_password_env(self, tmp_path: Path, env_field: str) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            f"""\
courses:
  - slug: "blank-access-env"
    source:
      type: "local"
      path: "./course"
    access:
      mode: "public"
      {env_field}: ""
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    def test_rejects_unknown_course_source_type(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            """\
courses:
  - slug: "weird"
    source:
      type: "s3"
      bucket: "courses"
""",
            encoding="utf-8",
        )

        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)


class TestPlatformThemeValidation:
    @pytest.mark.parametrize("field_name", ["accent", "accent_dark"])
    @pytest.mark.parametrize("bad_color", ["", "1e3a8a", "#fff", "#12345g", "#12345678", "red"])
    def test_rejects_invalid_hex_colors(
        self, tmp_path: Path, field_name: str, bad_color: str
    ) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            f"""\
platform:
  theme:
    {field_name}: "{bad_color}"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    @pytest.mark.parametrize("bad_mode", ["system", "sepia", ""])
    def test_rejects_invalid_mode(self, tmp_path: Path, bad_mode: str) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            f"""\
platform:
  theme:
    mode: "{bad_mode}"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    def test_rejects_custom_css_referencing_adr_0008(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            """\
platform:
  theme:
    custom_css: "branding/override.css"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError, match=r"(?s)custom_css.*ADR-0008"):
            load_platform_config(cfg_file)

    @pytest.mark.parametrize("extra_key", ["font", "custom_js"])
    def test_rejects_unsupported_platform_theme_keys_referencing_adr_0008(
        self, tmp_path: Path, extra_key: str
    ) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            f"""\
platform:
  theme:
    {extra_key}: "value"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError, match=rf"(?s){extra_key}.*ADR-0008"):
            load_platform_config(cfg_file)

    @pytest.mark.parametrize("field_name", ["logo", "favicon"])
    @pytest.mark.parametrize(
        "bad_path",
        [
            "../outside.svg",
            "assets/../../outside.png",
            "/etc/logo.svg",
            "C:\\logo.png",
            "\\\\server\\share\\logo.svg",
            ".",
            "",
            "   ",
        ],
    )
    def test_rejects_bad_asset_paths(
        self, tmp_path: Path, field_name: str, bad_path: str
    ) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        escaped = bad_path.replace("\\", "\\\\")
        cfg_file.write_text(
            f"""\
platform:
  theme:
    {field_name}: "{escaped}"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    def test_rejects_null_byte_in_asset_path(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "polymd.yaml"
        cfg_file.write_text(
            """\
platform:
  theme:
    logo: "assets/logo\\u0000.svg"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError):
            load_platform_config(cfg_file)

    def test_rejects_symlink_escaping_config_dir(self, tmp_path: Path) -> None:
        outside_dir = tmp_path / "outside"
        outside_dir.mkdir()
        secret_file = outside_dir / "logo.svg"
        secret_file.write_text("<svg></svg>", encoding="utf-8")

        app_dir = tmp_path / "app"
        app_dir.mkdir()
        symlink_path = app_dir / "logo.svg"
        try:
            symlink_path.symlink_to(secret_file)
        except OSError:
            pytest.skip("Symlink creation requires elevated privileges on this host.")

        cfg_file = app_dir / "polymd.yaml"
        cfg_file.write_text(
            """\
platform:
  theme:
    logo: "logo.svg"
""",
            encoding="utf-8",
        )
        with pytest.raises(ConfigValidationError, match="logo"):
            load_platform_config(cfg_file)
