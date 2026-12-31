"""Pydantic v2 schemas and loader for Platform Config (``polymd.yaml``)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from polymd.config.exceptions import (
    ConfigFileNotFoundError,
    ConfigParseError,
    ConfigValidationError,
    PathTraversalError,
)
from polymd.config.paths import resolve_safe_path, validate_relative_path

Language = Literal["en", "fr"]
AccessMode = Literal["public", "password"]
ThemeMode = Literal["light", "dark", "auto"]
PythonRuntimeMode = Literal["disabled", "local", "cdn"]

DEFAULT_PYODIDE_VERSION = "0.27.5"
DEFAULT_PYODIDE_CDN_URL = f"https://cdn.jsdelivr.net/pyodide/v{DEFAULT_PYODIDE_VERSION}/full/"

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
SESSION_ID_PATTERN = r"^[a-z0-9_-]+$"
HEX_COLOR_PATTERN = r"^#[0-9a-fA-F]{6}$"

_SLUG_RE = re.compile(SLUG_PATTERN)
_HEX_COLOR_RE = re.compile(HEX_COLOR_PATTERN)


def _validate_non_empty_str(value: str, field_name: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must not be empty or whitespace-only.")
    return stripped


def _validate_optional_env_name(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        raise ValueError("Environment variable name must not be empty or whitespace-only.")
    return stripped


def _validate_hex_color(value: str, field_name: str) -> str:
    if not _HEX_COLOR_RE.fullmatch(value):
        raise ValueError(
            f"Invalid theme {field_name} color {value!r}; must match {HEX_COLOR_PATTERN}."
        )
    return value


def _validate_optional_asset_path(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = validate_relative_path(value)
    if normalized == ".":
        raise ValueError("Theme asset path must reference a file, not '.'.")
    return normalized


class PlatformThemeConfig(BaseModel):
    """Optional declarative platform-level theme settings in ``polymd.yaml``."""

    model_config = ConfigDict(extra="forbid")

    accent: str = "#1e3a8a"
    accent_dark: str | None = None
    mode: ThemeMode = "auto"
    logo: str | None = None
    favicon: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _reject_disallowed_keys(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        allowed = set(cls.model_fields)
        extras = sorted(set(data) - allowed)
        if not extras:
            return data
        if "custom_css" in extras:
            raise ValueError(
                "'custom_css' is disallowed in declarative themes "
                "(see ADR-0008: custom CSS, JavaScript, and template overrides are prohibited)."
            )
        extra_list = ", ".join(extras)
        allowed_list = ", ".join(sorted(allowed))
        raise ValueError(
            f"Unsupported theme key(s): {extra_list}. "
            f"Declarative themes only allow: {allowed_list} (see ADR-0008)."
        )

    @field_validator("accent")
    @classmethod
    def _check_accent(cls, value: str) -> str:
        return _validate_hex_color(value, "accent")

    @field_validator("accent_dark")
    @classmethod
    def _check_accent_dark(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_hex_color(value, "accent_dark")

    @field_validator("logo", "favicon")
    @classmethod
    def _check_asset_paths(cls, value: str | None) -> str | None:
        return _validate_optional_asset_path(value)


class PythonRuntimeConfig(BaseModel):
    """Optional opt-in Python Runtime configuration in ``polymd.yaml``."""

    model_config = ConfigDict(extra="forbid")

    mode: PythonRuntimeMode = "disabled"
    local_dir: str | None = None
    resolved_local_dir: Path | None = Field(default=None, exclude=True)
    cdn_url: str | None = None
    allow_pypi: bool = False

    @field_validator("local_dir")
    @classmethod
    def _check_local_dir(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if "\x00" in value:
            raise ValueError("python_runtime.local_dir must not contain null bytes.")
        return _validate_non_empty_str(value, "python_runtime.local_dir")

    @field_validator("cdn_url")
    @classmethod
    def _check_cdn_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = _validate_non_empty_str(value, "python_runtime.cdn_url")
        parsed = urlparse(cleaned)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            raise ValueError(
                f"Invalid python_runtime.cdn_url {value!r}; must use http:// or https:// with a host."
            )
        return cleaned if cleaned.endswith("/") else f"{cleaned}/"

    @model_validator(mode="after")
    def _check_mode_constraints(self) -> PythonRuntimeConfig:
        if self.mode == "local" and self.local_dir is None:
            raise ValueError(
                "platform.python_runtime.local_dir is required when mode is 'local'."
            )
        if self.allow_pypi and self.mode != "cdn":
            raise ValueError(
                "platform.python_runtime.allow_pypi=true is only permitted when mode is 'cdn'."
            )
        if self.mode == "cdn" and self.cdn_url is None:
            self.cdn_url = DEFAULT_PYODIDE_CDN_URL
        return self


class PlatformConfig(BaseModel):
    """Platform-level settings in ``polymd.yaml``."""

    title: str = "PolyMD"
    subtitle: str = ""
    default_language: Language = "en"
    data_dir: str = "./data_persist"
    sync_on_startup: bool = True
    sync_timeout_seconds: int = Field(default=120, ge=5)
    theme: PlatformThemeConfig = Field(default_factory=PlatformThemeConfig)
    python_runtime: PythonRuntimeConfig = Field(default_factory=PythonRuntimeConfig)


class GitCourseSource(BaseModel):
    """Remote Git repository Course Source."""

    type: Literal["git"] = "git"
    url: str
    branch: str = "main"
    subdir: str = "."
    token_env: str | None = None
    ssh_key_env: str | None = None

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str) -> str:
        return _validate_non_empty_str(value, "url")

    @field_validator("branch")
    @classmethod
    def _check_branch(cls, value: str) -> str:
        return _validate_non_empty_str(value, "branch")

    @field_validator("subdir")
    @classmethod
    def _check_subdir(cls, value: str) -> str:
        return validate_relative_path(value)

    @field_validator("token_env", "ssh_key_env")
    @classmethod
    def _check_env_vars(cls, value: str | None) -> str | None:
        return _validate_optional_env_name(value)

    @model_validator(mode="after")
    def _check_exclusive_git_auth(self) -> GitCourseSource:
        if self.token_env is not None and self.ssh_key_env is not None:
            raise ValueError(
                "Git source must not specify both 'token_env' and 'ssh_key_env' simultaneously."
            )
        return self


class LocalCourseSource(BaseModel):
    """Local filesystem directory Course Source for authoring."""

    type: Literal["local"] = "local"
    path: str
    resolved_path: Path | None = None

    @field_validator("path")
    @classmethod
    def _check_path(cls, value: str) -> str:
        return _validate_non_empty_str(value, "path")


CourseSource = Annotated[GitCourseSource | LocalCourseSource, Field(discriminator="type")]


class CourseAccessConfig(BaseModel):
    """Per-Course Access Mode and password environment variable references."""

    mode: AccessMode = "public"
    student_password_env: str | None = None
    demo_password_env: str | None = None
    teacher_password_env: str | None = None

    @field_validator("student_password_env", "demo_password_env", "teacher_password_env")
    @classmethod
    def _check_env_vars(cls, value: str | None) -> str | None:
        return _validate_optional_env_name(value)

    @model_validator(mode="after")
    def _check_password_mode_requirements(self) -> CourseAccessConfig:
        if self.mode == "password" and self.student_password_env is None:
            raise ValueError(
                "Access mode 'password' requires a non-empty 'student_password_env'."
            )
        return self


class CourseEntry(BaseModel):
    """Single registered Course declaration inside ``polymd.yaml``."""

    slug: str
    source: CourseSource
    listed: bool = True
    access: CourseAccessConfig = Field(default_factory=CourseAccessConfig)
    webhook_secret_env: str | None = None

    @field_validator("slug")
    @classmethod
    def _check_slug(cls, value: str) -> str:
        if not _SLUG_RE.fullmatch(value):
            raise ValueError(
                f"Invalid course slug {value!r}; must match {SLUG_PATTERN}."
            )
        return value

    @field_validator("webhook_secret_env")
    @classmethod
    def _check_webhook_secret_env(cls, value: str | None) -> str | None:
        return _validate_optional_env_name(value)


class PolymdConfig(BaseModel):
    """Top-level validated representation of ``polymd.yaml``."""

    platform: PlatformConfig = Field(default_factory=PlatformConfig)
    courses: list[CourseEntry] = Field(default_factory=list)
    config_dir: Path | None = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def _check_unique_slugs(self) -> PolymdConfig:
        seen: set[str] = set()
        duplicates: list[str] = []
        for course in self.courses:
            if course.slug in seen:
                duplicates.append(course.slug)
            seen.add(course.slug)
        if duplicates:
            dup_list = ", ".join(sorted(set(duplicates)))
            raise ValueError(f"Duplicate course slug(s) found: {dup_list}.")
        return self

    def get_course(self, slug: str) -> CourseEntry | None:
        """Return the ``CourseEntry`` matching ``slug``, or ``None`` if not found."""
        for course in self.courses:
            if course.slug == slug:
                return course
        return None

    def listed_courses(self) -> list[CourseEntry]:
        """Return all courses with ``listed=True`` preserving declaration order."""
        return [course for course in self.courses if course.listed]


def load_platform_config(config_path: str | Path) -> PolymdConfig:
    """Read, safe-load YAML, validate ``PolymdConfig``, and resolve local paths.

    Relative ``LocalCourseSource.path`` values are resolved against the parent
    directory of ``config_path`` (stored in ``resolved_path`` while keeping
    ``path`` clean). Absolute paths are preserved as resolved absolute paths.

    Raises:
        ConfigFileNotFoundError: If ``config_path`` does not exist or is not a file.
        ConfigParseError: If YAML syntax is invalid or the root is not a mapping.
        ConfigValidationError: If Pydantic validation fails.
    """
    path = Path(config_path)
    if not path.exists() or not path.is_file():
        raise ConfigFileNotFoundError(f"Platform config file not found: {path}")

    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigParseError(f"Failed to read platform config file {path}: {exc}") from exc

    try:
        data = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise ConfigParseError(f"Malformed YAML in platform config {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ConfigParseError(
            f"Platform config root in {path} must be a YAML mapping, got {type(data).__name__}."
        )

    try:
        config = PolymdConfig.model_validate(data)
    except ValidationError as exc:
        raise ConfigValidationError(f"Invalid platform config in {path}: {exc}") from exc

    base_dir = path.resolve().parent
    config.config_dir = base_dir
    if config.platform.python_runtime.local_dir is not None:
        raw_runtime_dir = Path(config.platform.python_runtime.local_dir)
        if raw_runtime_dir.is_absolute():
            config.platform.python_runtime.resolved_local_dir = raw_runtime_dir.resolve()
        else:
            config.platform.python_runtime.resolved_local_dir = (
                base_dir / raw_runtime_dir
            ).resolve()
    for asset_field in ("logo", "favicon"):
        asset_value = getattr(config.platform.theme, asset_field)
        if asset_value is not None:
            try:
                resolve_safe_path(base_dir, asset_value, must_exist=False)
            except PathTraversalError as exc:
                raise ConfigValidationError(
                    f"Invalid platform.theme.{asset_field} in {path}: {exc}"
                ) from exc

    for course in config.courses:
        if isinstance(course.source, LocalCourseSource):
            raw_local = Path(course.source.path)
            if raw_local.is_absolute():
                course.source.resolved_path = raw_local.resolve()
            else:
                course.source.resolved_path = (base_dir / raw_local).resolve()

    return config
