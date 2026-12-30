"""Pydantic v2 schemas and loader for Course Manifest (``course.yaml``)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from polymd.config.exceptions import (
    ConfigFileNotFoundError,
    ConfigParseError,
    ConfigValidationError,
)
from polymd.config.paths import validate_relative_path
from polymd.config.platform import (
    SESSION_ID_PATTERN,
    Language,
    PlatformThemeConfig,
    _validate_non_empty_str,
)

ContentType = Literal["lesson", "slides", "lab", "quiz", "solution"]
ThemeFont = Literal["sans", "serif", "editorial"]
ContentWidth = Literal["standard", "wide"]

_SESSION_ID_RE = re.compile(SESSION_ID_PATTERN)


def _validate_optional_relative_path(value: str | None) -> str | None:
    if value is None:
        return None
    return validate_relative_path(value)


def _validate_id(value: str, field_name: str) -> str:
    if not _SESSION_ID_RE.fullmatch(value):
        raise ValueError(
            f"Invalid {field_name} {value!r}; must match {SESSION_ID_PATTERN}."
        )
    return value


def _check_unique_ids(ids: list[str], label: str) -> None:
    seen: set[str] = set()
    duplicates: list[str] = []
    for item_id in ids:
        if item_id in seen:
            duplicates.append(item_id)
        seen.add(item_id)
    if duplicates:
        dup_list = ", ".join(sorted(set(duplicates)))
        raise ValueError(f"Duplicate {label} id(s) found: {dup_list}.")


class ThemeConfig(PlatformThemeConfig):
    """Optional declarative Course Theme customization for a Course."""

    font: ThemeFont = "editorial"


class LayoutConfig(BaseModel):
    """Optional declarative Course Layout settings."""

    model_config = ConfigDict(extra="forbid")

    sidebar_collapsed: bool = False
    show_toc: bool = True
    show_durations: bool = True
    default_tab: ContentType | None = None
    content_width: ContentWidth = "standard"

    @model_validator(mode="before")
    @classmethod
    def _reject_disallowed_keys(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        allowed = set(cls.model_fields)
        extras = sorted(set(data) - allowed)
        if not extras:
            return data
        if "sessions_view" in extras:
            raise ValueError(
                "'sessions_view' has been removed from Course Layout "
                "(see ADR-0008: Course Home now renders a single editorial syllabus; "
                "use 'sidebar_collapsed' to control the default Course sidebar state)."
            )
        extra_list = ", ".join(extras)
        allowed_list = ", ".join(sorted(allowed))
        raise ValueError(
            f"Unsupported layout key(s): {extra_list}. "
            f"Declarative layouts only allow: {allowed_list} (see ADR-0008)."
        )


class DripDefaultsConfig(BaseModel):
    """Initial Drip Content state applied when no database state exists yet."""

    first_session_open: bool = True
    unlock_all: bool = False


class SlidesConfig(BaseModel):
    """Relative paths to Marp slide source and precompiled artifacts."""

    source: str | None = None
    html: str | None = None
    pdf: str | None = None

    @field_validator("source", "html", "pdf")
    @classmethod
    def _check_paths(cls, value: str | None) -> str | None:
        return _validate_optional_relative_path(value)


class SessionConfig(BaseModel):
    """Ordered teaching Session declared in ``course.yaml``."""

    id: str
    label: str | None = None
    title: str
    subtitle: str = ""
    duration: str = ""
    lesson: str | None = None
    slides: SlidesConfig | None = None
    lab: str | None = None
    quiz: str | None = None
    solution: str | None = None

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        return _validate_id(value, "session id")

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _validate_non_empty_str(value, "title")

    @field_validator("lesson", "lab", "quiz", "solution")
    @classmethod
    def _check_paths(cls, value: str | None) -> str | None:
        return _validate_optional_relative_path(value)

    def configured_content_types(self) -> tuple[ContentType, ...]:
        """Return configured Session Content Types in canonical order."""
        items: list[ContentType] = []
        if self.lesson is not None:
            items.append("lesson")
        if self.slides is not None and any(
            (self.slides.source, self.slides.html, self.slides.pdf)
        ):
            items.append("slides")
        if self.lab is not None:
            items.append("lab")
        if self.quiz is not None:
            items.append("quiz")
        if self.solution is not None:
            items.append("solution")
        return tuple(items)


class ResourcePageConfig(BaseModel):
    """Standalone Markdown resource page declared under ``resources.pages``."""

    id: str
    title: str
    description: str = ""
    file: str

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        return _validate_id(value, "resource page id")

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _validate_non_empty_str(value, "title")

    @field_validator("file")
    @classmethod
    def _check_file(cls, value: str) -> str:
        return validate_relative_path(value)


class CollectionConfig(BaseModel):
    """Searchable Markdown Collection directory declared under ``resources.collections``."""

    id: str
    title: str
    description: str = ""
    dir: str
    category_label: str | None = None

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        return _validate_id(value, "collection id")

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _validate_non_empty_str(value, "title")

    @field_validator("dir")
    @classmethod
    def _check_dir(cls, value: str) -> str:
        return validate_relative_path(value)


class ResourcesConfig(BaseModel):
    """Optional Course resources container."""

    pages: list[ResourcePageConfig] = Field(default_factory=list)
    collections: list[CollectionConfig] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_unique_resource_ids(self) -> ResourcesConfig:
        _check_unique_ids([page.id for page in self.pages], "resource page")
        _check_unique_ids([col.id for col in self.collections], "collection")
        return self


class ReportConfig(BaseModel):
    """Cohort Report directory configuration."""

    dir: str
    title: str | None = None

    @field_validator("dir")
    @classmethod
    def _check_dir(cls, value: str) -> str:
        return validate_relative_path(value)


class AssessmentsConfig(BaseModel):
    """Optional Course assessments container."""

    rubric: str | None = None
    peer_review: str | None = None
    final_exam: str | None = None
    reports: ReportConfig | None = None

    @field_validator("rubric", "peer_review", "final_exam")
    @classmethod
    def _check_paths(cls, value: str | None) -> str | None:
        return _validate_optional_relative_path(value)


class CourseManifest(BaseModel):
    """Top-level validated representation of ``course.yaml``."""

    schema_version: Literal["1"] = "1"
    title: str
    code: str = ""
    subtitle: str = ""
    description: str = ""
    organization: str = ""
    duration: str = ""
    language: Language = "en"
    repo_url: str | None = None
    theme: ThemeConfig = Field(default_factory=ThemeConfig)
    layout: LayoutConfig = Field(default_factory=LayoutConfig)
    defaults: DripDefaultsConfig = Field(default_factory=DripDefaultsConfig)
    sessions: list[SessionConfig] = Field(default_factory=list)
    resources: ResourcesConfig | None = None
    assessments: AssessmentsConfig | None = None

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _validate_non_empty_str(value, "title")

    @field_validator("repo_url")
    @classmethod
    def _check_repo_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Invalid repo_url; must be a non-empty http:// or https:// URL.")
        parsed = urlparse(cleaned)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            raise ValueError(
                f"Invalid repo_url {value!r}; must use http:// or https:// with a host."
            )
        return cleaned

    @model_validator(mode="after")
    def _check_unique_session_ids(self) -> CourseManifest:
        _check_unique_ids([session.id for session in self.sessions], "session")
        return self

    def has_resources(self) -> bool:
        """Return whether at least one resource page or collection is configured."""
        return bool(self.resources and (self.resources.pages or self.resources.collections))

    def has_assessments(self) -> bool:
        """Return whether any assessment element is configured."""
        return bool(
            self.assessments
            and any(
                (
                    self.assessments.rubric,
                    self.assessments.peer_review,
                    self.assessments.final_exam,
                    self.assessments.reports is not None,
                )
            )
        )

    def get_session(self, session_id: str) -> SessionConfig | None:
        """Return the ``SessionConfig`` matching ``session_id``, or ``None`` if absent."""
        for session in self.sessions:
            if session.id == session_id:
                return session
        return None


def load_course_manifest(course_dir: str | Path) -> CourseManifest:
    """Load and validate a Course Manifest (``course.yaml``).

    Accepts either a course root directory (loads ``<course_dir>/course.yaml``)
    or a direct path to a ``.yaml``/``.yml`` file.

    Raises:
        ConfigFileNotFoundError: If the manifest file does not exist or is not a file.
        ConfigParseError: If YAML syntax is invalid or the root is not a mapping.
        ConfigValidationError: If Pydantic validation fails.
    """
    target = Path(course_dir)
    if target.suffix.lower() in {".yaml", ".yml"} and not target.is_dir():
        manifest_path = target
    else:
        manifest_path = target / "course.yaml"

    if not manifest_path.exists() or not manifest_path.is_file():
        raise ConfigFileNotFoundError(f"Course manifest file not found: {manifest_path}")

    try:
        raw_text = manifest_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigParseError(
            f"Failed to read course manifest file {manifest_path}: {exc}"
        ) from exc

    try:
        data = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise ConfigParseError(
            f"Malformed YAML in course manifest {manifest_path}: {exc}"
        ) from exc

    if not isinstance(data, dict):
        raise ConfigParseError(
            f"Course manifest root in {manifest_path} must be a YAML mapping, "
            f"got {type(data).__name__}."
        )

    try:
        return CourseManifest.model_validate(data)
    except ValidationError as exc:
        raise ConfigValidationError(
            f"Invalid course manifest in {manifest_path}: {exc}"
        ) from exc
