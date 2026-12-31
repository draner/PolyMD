"""Command-line interface for PolyMD."""

import json
import os
import re
import shutil
import subprocess
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv
from fastapi import FastAPI

from polymd import __version__
from polymd.config import (
    ConfigError,
    CourseAccessConfig,
    CourseEntry,
    CourseManifest,
    GitCourseSource,
    LocalCourseSource,
    PathTraversalError,
    PlatformConfig,
    PlatformThemeConfig,
    PolymdConfig,
    SlidesConfig,
    accessible_ink,
    compute_accessible_dark_accent,
    contrast_ratio,
    load_course_manifest,
    load_platform_config,
    load_settings,
    resolve_safe_path,
)
from polymd.markdown import (
    Diagnostic,
    DocumentParseError,
    FrontmatterError,
    check_markdown_links,
    parse_cohort_report,
    parse_collection,
    parse_lab,
    parse_lesson,
    parse_notebook,
    parse_page,
    parse_quiz,
    parse_slides,
    parse_solution,
)

SCAFFOLD_ROOT = Path(__file__).resolve().parent / "templates_scaffold"
DEFAULT_TEMPLATE = "full"
SUPPORTED_TEMPLATES: tuple[str, ...] = ("full",)
DEFAULT_TITLES: dict[str, str] = {
    "en": "Introduction to My Course",
    "fr": "Introduction à mon cours",
}
DEFAULT_COURSE_CODE = "COURSE-101"

app = typer.Typer(
    name="polymd",
    help="Multi-course Markdown teaching platform powered by Git repositories.",
    no_args_is_help=True,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"polymd {__version__}")
        raise typer.Exit()


@app.callback()
def callback(
    version: Annotated[
        bool | None,
        typer.Option(
            "--version",
            "-V",
            help="Show the PolyMD version and exit.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = None,
) -> None:
    """PolyMD CLI root callback."""


def _slugify_course_name(raw_name: str) -> str:
    """Derive a URL-safe ``SLUG_PATTERN``-compatible course slug from a directory name."""
    normalized = unicodedata.normalize("NFKD", raw_name)
    ascii_only = "".join(ch for ch in normalized if not unicodedata.combining(ch)).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_only).strip("-")
    return slug or "course"


def _run_server(
    fastapi_app: FastAPI,
    *,
    host: str,
    port: int,
    reload: bool,
) -> None:
    """Start the Uvicorn ASGI server for the given FastAPI application."""
    import uvicorn

    effective_reload = reload
    if reload:
        typer.echo(
            "[WARNING] '--reload' requires an ASGI import string when starting Uvicorn; "
            "disabling auto-reload for the in-process app instance.",
            err=True,
        )
        effective_reload = False

    uvicorn.run(fastapi_app, host=host, port=port, reload=effective_reload)


def _copy_scaffold_file(
    src: Path,
    dest: Path,
    *,
    replacements: dict[str, str] | None = None,
) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    content = src.read_text(encoding="utf-8")
    if replacements:
        for placeholder, value in replacements.items():
            content = content.replace(placeholder, value)
    dest.write_text(content, encoding="utf-8")


@app.command()
def init(
    target_dir: Annotated[
        Path,
        typer.Argument(help="Directory where the new course will be created."),
    ],
    lang: Annotated[
        str,
        typer.Option("--lang", help="Course scaffold language ('en' or 'fr')."),
    ] = "en",
    template: Annotated[
        str,
        typer.Option("--template", help="Starter template name (default: 'full')."),
    ] = DEFAULT_TEMPLATE,
    title: Annotated[
        str | None,
        typer.Option("--title", help="Course title written to course.yaml and README.md."),
    ] = None,
    code: Annotated[
        str | None,
        typer.Option("--code", help="Short course code badge (default: COURSE-101)."),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", help="Allow scaffolding into a non-empty directory."),
    ] = False,
) -> None:
    """Scaffold a new PolyMD course repository with Forgejo and GitHub Marp CI workflows."""
    normalized_template = template.strip().lower()
    if normalized_template not in SUPPORTED_TEMPLATES:
        typer.echo(
            f"Unsupported template '{template}'. Expected one of: {', '.join(SUPPORTED_TEMPLATES)}.",
            err=True,
        )
        raise typer.Exit(code=1)

    normalized_lang = lang.strip().lower()
    if normalized_lang not in DEFAULT_TITLES:
        typer.echo(
            f"Unsupported language '{lang}'. Expected one of: {', '.join(sorted(DEFAULT_TITLES))}.",
            err=True,
        )
        raise typer.Exit(code=1)

    if target_dir.exists() and not target_dir.is_dir():
        typer.echo(f"Target path exists and is not a directory: {target_dir}", err=True)
        raise typer.Exit(code=1)

    if target_dir.is_dir() and any(target_dir.iterdir()) and not force:
        typer.echo(
            f"Target directory '{target_dir}' is not empty. Pass --force to overwrite scaffold files.",
            err=True,
        )
        raise typer.Exit(code=1)

    resolved_title = title.strip() if title and title.strip() else DEFAULT_TITLES[normalized_lang]
    resolved_code = code.strip() if code and code.strip() else DEFAULT_COURSE_CODE

    target_dir.mkdir(parents=True, exist_ok=True)
    lang_dir = SCAFFOLD_ROOT / normalized_template / normalized_lang
    replacements = {
        "__POLYMD_TITLE_YAML__": json.dumps(resolved_title, ensure_ascii=False),
        "__POLYMD_CODE_YAML__": json.dumps(resolved_code, ensure_ascii=False),
        "__POLYMD_TITLE__": resolved_title,
        "__POLYMD_CODE__": resolved_code,
    }

    for src in sorted(p for p in lang_dir.rglob("*") if p.is_file()):
        rel = src.relative_to(lang_dir)
        _copy_scaffold_file(src, target_dir / rel, replacements=replacements)

    _copy_scaffold_file(SCAFFOLD_ROOT / "gitignore.tmpl", target_dir / ".gitignore")
    _copy_scaffold_file(
        SCAFFOLD_ROOT / "workflows" / "forgejo-build-slides.yml",
        target_dir / ".forgejo" / "workflows" / "build-slides.yml",
    )
    _copy_scaffold_file(
        SCAFFOLD_ROOT / "workflows" / "github-build-slides.yml",
        target_dir / ".github" / "workflows" / "build-slides.yml",
    )
    typer.echo(
        f"Initialized PolyMD course ({normalized_template}/{normalized_lang}) at {target_dir}"
    )


def _run_validation_check(
    rel_path: str,
    check: Callable[[], tuple[Diagnostic, ...]],
    diagnostics: list[Diagnostic],
) -> None:
    try:
        diagnostics.extend(check())
    except PathTraversalError as exc:
        diagnostics.append(
            Diagnostic(severity="error", code="path_traversal", message=str(exc), path=rel_path)
        )
    except FrontmatterError as exc:
        diagnostics.append(
            Diagnostic(severity="error", code="invalid_frontmatter", message=str(exc), path=rel_path)
        )
    except DocumentParseError as exc:
        diagnostics.append(
            Diagnostic(severity="error", code="document_parse_error", message=str(exc), path=rel_path)
        )
    except FileNotFoundError:
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="missing_file",
                message=f"Referenced path does not exist: {rel_path}",
                path=rel_path,
            )
        )
    except UnicodeDecodeError as exc:
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="invalid_encoding",
                message=f"File is not valid UTF-8: {exc}",
                path=rel_path,
            )
        )
    except OSError as exc:
        diagnostics.append(
            Diagnostic(severity="error", code="io_error", message=str(exc), path=rel_path)
        )


LIGHT_SURFACE_HEX = "#ffffff"
DARK_SURFACE_HEX = "#1c1b18"
WCAG_AA_MIN_RATIO = 4.5


def _validate_theme_contrast(
    theme: PlatformThemeConfig,
    *,
    prefix: str,
    config_path: str,
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []

    light_ratio = contrast_ratio(theme.accent, LIGHT_SURFACE_HEX)
    if light_ratio < WCAG_AA_MIN_RATIO:
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="low_contrast_accent",
                message=(
                    f"{prefix}.accent ({theme.accent}) has insufficient WCAG AA contrast "
                    f"({light_ratio:.2f}:1 < {WCAG_AA_MIN_RATIO:.1f}:1) against light surface "
                    f"{LIGHT_SURFACE_HEX}."
                ),
                path=config_path,
                hint=(
                    f"Choose a darker {prefix}.accent color with at least 4.5:1 contrast "
                    f"against {LIGHT_SURFACE_HEX} (e.g., '#1e3a8a'). Button foreground ink "
                    "is chosen automatically for contrast."
                ),
            )
        )

    if theme.accent_dark is not None:
        dark_ratio = contrast_ratio(theme.accent_dark, DARK_SURFACE_HEX)
        if dark_ratio < WCAG_AA_MIN_RATIO:
            suggestion = compute_accessible_dark_accent(
                theme.accent_dark,
                surface=DARK_SURFACE_HEX,
                min_ratio=WCAG_AA_MIN_RATIO,
            )
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="low_contrast_accent_dark",
                    message=(
                        f"{prefix}.accent_dark ({theme.accent_dark}) has insufficient WCAG AA "
                        f"contrast ({dark_ratio:.2f}:1 < {WCAG_AA_MIN_RATIO:.1f}:1) against "
                        f"dark surface {DARK_SURFACE_HEX}."
                    ),
                    path=config_path,
                    hint=(
                        f"Try '{suggestion}' or omit '{prefix}.accent_dark' to use "
                        "the automatic WCAG AA lightened fallback."
                    ),
                )
            )
        ink = accessible_ink(theme.accent_dark)
        ink_ratio = contrast_ratio(ink, theme.accent_dark)
        if ink_ratio < WCAG_AA_MIN_RATIO:
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="low_contrast_accent_dark_ink",
                    message=(
                        f"{prefix}.accent_dark ({theme.accent_dark}) has insufficient button ink "
                        f"contrast ({ink_ratio:.2f}:1 < {WCAG_AA_MIN_RATIO:.1f}:1) with {ink}."
                    ),
                    path=config_path,
                    hint=(
                        f"Adjust '{prefix}.accent_dark' lighter or darker so button text "
                        "achieves at least 4.5:1 contrast."
                    ),
                )
            )

    return diagnostics


def _validate_theme_assets(
    theme: PlatformThemeConfig,
    *,
    prefix: str,
    base_dir: Path,
    config_path: str,
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    root = base_dir.resolve()
    for field_name in ("logo", "favicon"):
        raw_asset = getattr(theme, field_name)
        if raw_asset is None:
            continue
        try:
            target = resolve_safe_path(root, raw_asset, must_exist=False)
        except PathTraversalError as exc:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="path_traversal",
                    message=f"{prefix}.{field_name} escapes root directory: {exc}",
                    path=config_path,
                    hint=(
                        f"Place the {field_name} file inside the configuration root directory "
                        "and use a relative path without '..' or external symlinks."
                    ),
                )
            )
            continue
        if not target.exists() or not target.is_file():
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="missing_theme_asset",
                    message=(
                        f"Declared {prefix}.{field_name} file does not exist: {raw_asset}"
                    ),
                    path=config_path,
                    hint=(
                        f"Add the asset file at '{raw_asset}' or remove "
                        f"'{prefix}.{field_name}' from {config_path}."
                    ),
                )
            )
    return diagnostics


def _validate_manifest_documents(manifest: CourseManifest, course_root: Path) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    root = course_root.resolve()
    seen_md_paths: set[Path] = set()

    def scan_markdown_file(rel: str) -> None:
        try:
            doc_path = resolve_safe_path(root, rel, must_exist=True)
        except (PathTraversalError, FileNotFoundError):
            return
        if doc_path in seen_md_paths or not doc_path.is_file():
            return
        seen_md_paths.add(doc_path)
        try:
            text = doc_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return
        display_rel = doc_path.relative_to(root).as_posix()
        diagnostics.extend(
            check_markdown_links(
                text,
                doc_path=doc_path,
                course_root=root,
                display_path=display_rel,
            )
        )

    def scan_markdown_dir(rel_dir: str) -> None:
        try:
            dir_path = resolve_safe_path(root, rel_dir, must_exist=True)
        except (PathTraversalError, FileNotFoundError):
            return
        if not dir_path.is_dir():
            return
        for md_file in sorted(p for p in dir_path.iterdir() if p.suffix.lower() == ".md"):
            try:
                rel_item = md_file.relative_to(root).as_posix()
            except ValueError:
                continue
            scan_markdown_file(rel_item)

    def check_lesson(rel: str) -> None:
        _run_validation_check(rel, lambda: parse_lesson(resolve_safe_path(root, rel), root).diagnostics, diagnostics)
        scan_markdown_file(rel)

    def check_solution(rel: str) -> None:
        _run_validation_check(rel, lambda: parse_solution(resolve_safe_path(root, rel), root).diagnostics, diagnostics)
        scan_markdown_file(rel)

    def check_lab(rel: str) -> None:
        _run_validation_check(rel, lambda: parse_lab(resolve_safe_path(root, rel), root).diagnostics, diagnostics)
        scan_markdown_file(rel)

    def check_quiz(rel: str) -> None:
        _run_validation_check(
            rel,
            lambda: parse_quiz(resolve_safe_path(root, rel), course_root=root, strict=False).diagnostics,
            diagnostics,
        )
        scan_markdown_file(rel)

    def check_page(rel: str) -> None:
        _run_validation_check(rel, lambda: parse_page(resolve_safe_path(root, rel), root).diagnostics, diagnostics)
        scan_markdown_file(rel)

    def check_collection(rel: str) -> None:
        _run_validation_check(
            rel,
            lambda: parse_collection(resolve_safe_path(root, rel), root, strict=False).diagnostics,
            diagnostics,
        )
        scan_markdown_dir(rel)

    def check_reports(rel: str) -> None:
        _run_validation_check(
            rel,
            lambda: parse_cohort_report(resolve_safe_path(root, rel), root).diagnostics,
            diagnostics,
        )
        scan_markdown_dir(rel)

    def check_slides(label: str, cfg: SlidesConfig) -> None:
        _run_validation_check(label, lambda: parse_slides(cfg, root).diagnostics, diagnostics)
        if cfg.source is not None:
            scan_markdown_file(cfg.source)

    def check_notebook(rel: str) -> None:
        try:
            nb_path = resolve_safe_path(root, rel, must_exist=True)
        except PathTraversalError as exc:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="path_traversal",
                    message=str(exc),
                    path=rel,
                    hint=(
                        "Keep notebook files inside the course root directory "
                        "without '..' or external symlinks."
                    ),
                )
            )
            return
        except FileNotFoundError:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="missing_file",
                    message=f"Referenced path does not exist: {rel}",
                    path=rel,
                    hint="Create the .ipynb file or update course.yaml.",
                )
            )
            return

        if not nb_path.is_file():
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="invalid_notebook",
                    message=f"Notebook path exists but is not a file: {rel}",
                    path=rel,
                    hint="Point course.yaml to a valid nbformat v4 .ipynb file.",
                )
            )
            return

        try:
            nb_doc = parse_notebook(nb_path, root)
        except DocumentParseError as exc:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="invalid_notebook",
                    message=str(exc),
                    path=rel,
                    hint=(
                        "Ensure the file is valid UTF-8 JSON conforming to nbformat v4 "
                        "with a 'cells' array of markdown, code, or raw cells."
                    ),
                )
            )
            return
        except OSError as exc:
            diagnostics.append(
                Diagnostic(severity="error", code="io_error", message=str(exc), path=rel)
            )
            return

        diagnostics.extend(nb_doc.diagnostics)

    def check_notebook_files(files: Sequence[str], *, notebook_rel: str) -> None:
        for file_rel in files:
            try:
                target = resolve_safe_path(root, file_rel, must_exist=False)
            except PathTraversalError as exc:
                diagnostics.append(
                    Diagnostic(
                        severity="error",
                        code="path_traversal",
                        message=str(exc),
                        path=file_rel,
                        hint=(
                            "Keep notebook files[] entries inside the course root directory "
                            "without '..' or external symlinks."
                        ),
                    )
                )
                continue
            if not target.exists() or not target.is_file():
                diagnostics.append(
                    Diagnostic(
                        severity="error",
                        code="missing_notebook_file",
                        message=(
                            f"Notebook data file declared for '{notebook_rel}' "
                            f"does not exist or is not a file: {file_rel}"
                        ),
                        path=file_rel,
                        hint=(
                            f"Add '{file_rel}' to the course repository or remove it "
                            f"from files[] in course.yaml."
                        ),
                    )
                )

    diagnostics.extend(
        _validate_theme_contrast(
            manifest.theme,
            prefix="theme",
            config_path="course.yaml",
        )
    )
    diagnostics.extend(
        _validate_theme_assets(
            manifest.theme,
            prefix="theme",
            base_dir=root,
            config_path="course.yaml",
        )
    )

    for session in manifest.sessions:
        if session.lesson is not None:
            check_lesson(session.lesson)
        if session.slides is not None:
            slides_label = (
                session.slides.source
                or session.slides.html
                or session.slides.pdf
                or session.id
            )
            check_slides(slides_label, session.slides)
        lab_nb_path = session.lab_notebook_path()
        if lab_nb_path is not None:
            check_notebook(lab_nb_path)
            check_notebook_files(session.lab_files(), notebook_rel=lab_nb_path)
        lab_md_path = session.lab_markdown_path()
        if lab_md_path is not None:
            check_lab(lab_md_path)
        if session.quiz is not None:
            check_quiz(session.quiz)
        solution_nb_path = session.solution_notebook_path()
        if solution_nb_path is not None:
            check_notebook(solution_nb_path)
        solution_md_path = session.solution_markdown_path()
        if solution_md_path is not None:
            check_solution(solution_md_path)

    if manifest.resources is not None:
        for page in manifest.resources.pages:
            check_page(page.file)
        for col in manifest.resources.collections:
            check_collection(col.dir)

    if manifest.assessments is not None:
        if manifest.assessments.rubric is not None:
            check_page(manifest.assessments.rubric)
        if manifest.assessments.peer_review is not None:
            check_page(manifest.assessments.peer_review)
        if manifest.assessments.final_exam is not None:
            check_quiz(manifest.assessments.final_exam)
        if manifest.assessments.reports is not None:
            check_reports(manifest.assessments.reports.dir)

    return diagnostics


def _emit_validation_result(
    diagnostics: Sequence[Diagnostic],
    *,
    target: Path,
    mode: str,
    strict: bool,
    output_format: str,
) -> bool:
    """Print validation diagnostics in text or JSON format and return True if failed."""
    error_count = sum(1 for diag in diagnostics if diag.severity == "error")
    warning_count = sum(1 for diag in diagnostics if diag.severity == "warning")
    failed = error_count > 0 or (strict and warning_count > 0)

    if output_format == "json":
        payload = {
            "valid": not failed,
            "mode": mode,
            "target": str(target),
            "errors": error_count,
            "warnings": warning_count,
            "diagnostics": [
                {
                    "severity": diag.severity,
                    "code": diag.code,
                    "path": diag.path,
                    "line": diag.line,
                    "message": diag.message,
                    "hint": diag.hint,
                }
                for diag in diagnostics
            ],
        }
        typer.echo(json.dumps(payload, indent=2, ensure_ascii=False))
        return failed

    for diag in diagnostics:
        location = f" ({diag.path})" if diag.path else ""
        if diag.line is not None:
            location = f" ({diag.path}:{diag.line})" if diag.path else f" (line {diag.line})"
        label = diag.severity.upper()
        line = f"[{label}] {diag.code}{location}: {diag.message}"
        is_err = diag.severity == "error"
        typer.echo(line, err=is_err)
        if diag.hint:
            typer.echo(f"  Hint: {diag.hint}", err=is_err)

    status = "failed" if failed else "passed"
    typer.echo(f"Validation {status}: {error_count} error(s), {warning_count} warning(s).")
    return failed


def _validate_course_target(course_dir: Path) -> list[Diagnostic]:
    if not course_dir.exists() or not course_dir.is_dir():
        return [
            Diagnostic(
                severity="error",
                code="missing_directory",
                message=f"Course directory does not exist: {course_dir}",
                path=str(course_dir),
                hint="Pass an existing course directory containing course.yaml.",
            )
        ]

    try:
        manifest = load_course_manifest(course_dir)
    except ConfigError as exc:
        return [
            Diagnostic(
                severity="error",
                code="invalid_course_manifest",
                message=str(exc),
                path="course.yaml",
                hint="Fix the schema or YAML error in course.yaml and re-run validation.",
            )
        ]

    return _validate_manifest_documents(manifest, course_dir)


def _iter_course_env_refs(course: CourseEntry) -> list[tuple[str, str]]:
    refs: list[tuple[str, str]] = []
    if isinstance(course.source, GitCourseSource):
        if course.source.token_env:
            refs.append(("source.token_env", course.source.token_env))
        if course.source.ssh_key_env:
            refs.append(("source.ssh_key_env", course.source.ssh_key_env))
    if course.access.student_password_env:
        refs.append(("access.student_password_env", course.access.student_password_env))
    if course.access.demo_password_env:
        refs.append(("access.demo_password_env", course.access.demo_password_env))
    if course.access.teacher_password_env:
        refs.append(("access.teacher_password_env", course.access.teacher_password_env))
    if course.webhook_secret_env:
        refs.append(("webhook_secret_env", course.webhook_secret_env))
    return refs


def _validate_platform_target(config_path: Path) -> list[Diagnostic]:
    config_label = config_path.name
    if not config_path.exists() or not config_path.is_file():
        return [
            Diagnostic(
                severity="error",
                code="missing_platform_config",
                message=f"Platform config file does not exist: {config_path}",
                path=str(config_path),
                hint="Pass an existing polymd.yaml file path or pass --course for a directory.",
            )
        ]

    try:
        config = load_platform_config(config_path)
    except ConfigError as exc:
        return [
            Diagnostic(
                severity="error",
                code="invalid_platform_config",
                message=str(exc),
                path=config_label,
                hint="Fix the schema, path confinement, or YAML error in polymd.yaml.",
            )
        ]

    base_dir = config_path.resolve().parent
    diagnostics: list[Diagnostic] = []
    diagnostics.extend(
        _validate_theme_contrast(
            config.platform.theme,
            prefix="platform.theme",
            config_path=config_label,
        )
    )
    diagnostics.extend(
        _validate_theme_assets(
            config.platform.theme,
            prefix="platform.theme",
            base_dir=base_dir,
            config_path=config_label,
        )
    )

    runtime_cfg = config.platform.python_runtime
    if runtime_cfg.mode == "local":
        runtime_dir = runtime_cfg.resolved_local_dir
        raw_local_dir = runtime_cfg.local_dir or ""
        if runtime_dir is None or not runtime_dir.exists():
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="missing_python_runtime_dir",
                    message=(
                        "platform.python_runtime.local_dir does not exist: "
                        f"{raw_local_dir}"
                    ),
                    path=config_label,
                    hint=(
                        "Create the local Pyodide runtime directory or update "
                        "platform.python_runtime.local_dir in polymd.yaml."
                    ),
                )
            )
        elif not runtime_dir.is_dir():
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="missing_python_runtime_dir",
                    message=(
                        "platform.python_runtime.local_dir is not a directory: "
                        f"{raw_local_dir}"
                    ),
                    path=config_label,
                    hint=(
                        "Point platform.python_runtime.local_dir to an extracted "
                        "Pyodide directory, not a file."
                    ),
                )
            )

    for entry in config.courses:
        for field_label, env_name in _iter_course_env_refs(entry):
            env_value = os.environ.get(env_name)
            if env_value is None or not env_value.strip():
                diagnostics.append(
                    Diagnostic(
                        severity="warning",
                        code="unset_env_var",
                        message=(
                            f"Environment variable '{env_name}' referenced by course "
                            f"'{entry.slug}' ({field_label}) is not set or empty."
                        ),
                        path=config_label,
                        hint=(
                            f"Set '{env_name}' in your environment or .env file "
                            "before running the server."
                        ),
                    )
                )

        if isinstance(entry.source, LocalCourseSource):
            local_dir = entry.source.resolved_path
            if local_dir is None or not local_dir.exists() or not local_dir.is_dir():
                diagnostics.append(
                    Diagnostic(
                        severity="error",
                        code="missing_local_course",
                        message=(
                            f"Local course directory for '{entry.slug}' does not exist: "
                            f"{entry.source.path}"
                        ),
                        path=f"{entry.slug}/{entry.source.path}",
                        hint="Create the local course directory or update source.path in polymd.yaml.",
                    )
                )
                continue

            for diag in _validate_course_target(local_dir):
                prefixed_path = f"{entry.slug}/{diag.path}" if diag.path else entry.slug
                diagnostics.append(replace(diag, path=prefixed_path))

    return diagnostics


def _resolve_validate_mode(target: Path, *, platform: bool, course: bool) -> str:
    if platform:
        return "platform"
    if course:
        return "course"
    if target.suffix.lower() in {".yaml", ".yml"} and not target.is_dir():
        return "platform"
    return "course"


@app.command()
def validate(
    target: Annotated[
        Path,
        typer.Argument(
            help="Path to a course directory (containing course.yaml) or a polymd.yaml file."
        ),
    ],
    strict: Annotated[
        bool,
        typer.Option("--strict", help="Treat warnings as validation errors (exit code 1)."),
    ] = False,
    output_format: Annotated[
        str,
        typer.Option("--format", help="Output format: 'text' or 'json'."),
    ] = "text",
    platform: Annotated[
        bool,
        typer.Option(
            "--platform",
            help="Validate target as a polymd.yaml Platform Config file.",
        ),
    ] = False,
    course: Annotated[
        bool,
        typer.Option(
            "--course",
            help="Validate target as a course directory containing course.yaml.",
        ),
    ] = False,
) -> None:
    """Validate a course directory or polymd.yaml Platform Config offline."""
    normalized_format = output_format.strip().lower()
    if normalized_format not in {"text", "json"}:
        typer.echo(
            f"[ERROR] Invalid format '{output_format}'. Expected one of: text, json.",
            err=True,
        )
        raise typer.Exit(code=1)

    if platform and course:
        typer.echo(
            "[ERROR] Cannot pass both '--platform' and '--course' simultaneously.",
            err=True,
        )
        raise typer.Exit(code=1)

    mode = _resolve_validate_mode(target, platform=platform, course=course)
    diagnostics = (
        _validate_platform_target(target)
        if mode == "platform"
        else _validate_course_target(target)
    )
    if _emit_validation_result(
        diagnostics,
        target=target,
        mode=mode,
        strict=strict,
        output_format=normalized_format,
    ):
        raise typer.Exit(code=1)


def _load_serve_dotenv(config: Path | None) -> list[Path]:
    """Load local ``.env`` files for ``polymd serve`` without overriding process env vars.

    Checks ``<config_dir>/.env`` first (when ``--config`` is provided), then
    ``<cwd>/.env``. Never walks up parent directories and never inspects ``--course``
    directories.
    """
    candidates: list[Path] = []
    if config is not None:
        candidates.append(config.resolve().parent / ".env")
    candidates.append(Path.cwd().resolve() / ".env")

    seen: set[Path] = set()
    loaded: list[Path] = []
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        if candidate.is_file():
            load_dotenv(dotenv_path=candidate, override=False, encoding="utf-8")
            loaded.append(candidate)
    return loaded


@app.command()
def serve(
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Path to polymd.yaml."),
    ] = None,
    course: Annotated[
        Path | None,
        typer.Option("--course", help="Preview a single local course without polymd.yaml."),
    ] = None,
    host: Annotated[
        str | None,
        typer.Option("--host", help="Bind host (defaults to HOST env var or 0.0.0.0)."),
    ] = None,
    port: Annotated[
        int | None,
        typer.Option(
            "--port",
            min=1,
            max=65535,
            help="Bind port (defaults to PORT env var or 8000).",
        ),
    ] = None,
    reload: Annotated[
        bool,
        typer.Option("--reload", help="Enable Uvicorn auto-reload for development."),
    ] = False,
) -> None:
    """Start the PolyMD web server."""
    if config is not None and course is not None:
        typer.echo(
            "[ERROR] Cannot pass both '--config' and '--course' simultaneously.",
            err=True,
        )
        raise typer.Exit(code=1)

    _load_serve_dotenv(config)

    try:
        settings = load_settings()
    except ConfigError as exc:
        typer.echo(f"[ERROR] {exc}", err=True)
        raise typer.Exit(code=1) from exc

    resolved_host = host if host is not None else settings.host
    resolved_port = port if port is not None else settings.port

    if course is not None:
        if not course.exists() or not course.is_dir():
            typer.echo(f"[ERROR] Course directory does not exist: {course}", err=True)
            raise typer.Exit(code=1)
        try:
            manifest = load_course_manifest(course)
        except ConfigError as exc:
            typer.echo(f"[ERROR] invalid_course_manifest (course.yaml): {exc}", err=True)
            raise typer.Exit(code=1) from exc

        resolved_dir = course.resolve()
        slug = _slugify_course_name(resolved_dir.name)
        polymd_config = PolymdConfig(
            platform=PlatformConfig(
                title=manifest.title,
                subtitle=manifest.subtitle,
                default_language=manifest.language,
                data_dir=str(resolved_dir / ".polymd"),
                sync_on_startup=False,
            ),
            courses=[
                CourseEntry(
                    slug=slug,
                    source=LocalCourseSource(
                        path=str(resolved_dir),
                        resolved_path=resolved_dir,
                    ),
                    listed=True,
                    access=CourseAccessConfig(mode="public"),
                )
            ],
        )
    else:
        config_path = config if config is not None else settings.polymd_config
        if not config_path.exists() or not config_path.is_file():
            typer.echo(f"[ERROR] Platform config file not found: {config_path}", err=True)
            raise typer.Exit(code=1)
        try:
            polymd_config = load_platform_config(config_path)
        except ConfigError as exc:
            typer.echo(f"[ERROR] {exc}", err=True)
            raise typer.Exit(code=1) from exc

    from polymd.web import create_app

    try:
        fastapi_app = create_app(polymd_config, settings)
    except (ConfigError, ValueError) as exc:
        typer.echo(f"[ERROR] {exc}", err=True)
        raise typer.Exit(code=1) from exc

    try:
        _run_server(
            fastapi_app,
            host=resolved_host,
            port=resolved_port,
            reload=reload,
        )
    finally:
        fastapi_app.state.polymd.engine.dispose()


def _resolve_marp_command() -> list[str] | None:
    """Locate ``marp`` on PATH first, then fall back to ``npx --yes @marp-team/marp-cli``."""
    marp_bin = shutil.which("marp")
    if marp_bin is not None:
        return [marp_bin]
    npx_bin = shutil.which("npx")
    if npx_bin is not None:
        return [npx_bin, "--yes", "@marp-team/marp-cli"]
    return None


def _run_subprocess(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute an external command safely without a shell."""
    return subprocess.run(
        list(args),
        cwd=cwd,
        shell=False,
        capture_output=True,
        text=True,
        check=False,
    )


@app.command("build-slides")
def build_slides(
    course_dir: Annotated[
        Path,
        typer.Argument(help="Path to a course directory containing slides."),
    ],
    output_format: Annotated[
        str,
        typer.Option("--format", help="Output format: 'all', 'html', or 'pdf'."),
    ] = "all",
    session: Annotated[
        str,
        typer.Option("--session", help="Session ID to compile, or 'all'."),
    ] = "all",
) -> None:
    """Compile Marp slide decks in a course directory to HTML and PDF."""
    normalized_format = output_format.strip().lower()
    if normalized_format not in {"all", "html", "pdf"}:
        typer.echo(
            f"[ERROR] Invalid format '{output_format}'. Expected one of: all, html, pdf.",
            err=True,
        )
        raise typer.Exit(code=1)

    if not course_dir.exists() or not course_dir.is_dir():
        typer.echo(f"[ERROR] Course directory does not exist: {course_dir}", err=True)
        raise typer.Exit(code=1)

    try:
        manifest = load_course_manifest(course_dir)
    except ConfigError as exc:
        typer.echo(f"[ERROR] invalid_course_manifest (course.yaml): {exc}", err=True)
        raise typer.Exit(code=1) from exc

    if session == "all":
        selected_sessions = manifest.sessions
    else:
        found = manifest.get_session(session)
        if found is None:
            typer.echo(f"[ERROR] Unknown session ID '{session}'.", err=True)
            raise typer.Exit(code=1)
        selected_sessions = [found]

    targets = [
        s for s in selected_sessions if s.slides is not None and s.slides.source is not None
    ]
    if not targets:
        typer.echo("No slide decks with a source file found to compile.")
        return

    marp_cmd = _resolve_marp_command()
    if marp_cmd is None:
        typer.echo(
            "[ERROR] Neither 'marp' nor 'npx' was found on PATH.\n"
            "Install Node.js and Marp CLI locally (e.g. `npm install -g @marp-team/marp-cli`),\n"
            "or push your course to compile slides automatically via the bundled CI workflows:\n"
            "  - .forgejo/workflows/build-slides.yml\n"
            "  - .github/workflows/build-slides.yml\n"
            "Run `polymd init <dir>` to scaffold these workflows if needed.",
            err=True,
        )
        raise typer.Exit(code=1)

    root = course_dir.resolve()
    formats = ("html", "pdf") if normalized_format == "all" else (normalized_format,)
    compiled_count = 0

    for sess in targets:
        assert sess.slides is not None and sess.slides.source is not None
        try:
            source_path = resolve_safe_path(root, sess.slides.source, must_exist=True)
            outputs: dict[str, Path] = {}
            if "html" in formats:
                outputs["html"] = (
                    resolve_safe_path(root, sess.slides.html)
                    if sess.slides.html is not None
                    else source_path.with_suffix(".html")
                )
            if "pdf" in formats:
                outputs["pdf"] = (
                    resolve_safe_path(root, sess.slides.pdf)
                    if sess.slides.pdf is not None
                    else source_path.with_suffix(".pdf")
                )
        except PathTraversalError as exc:
            typer.echo(f"[ERROR] path_traversal ({sess.id}): {exc}", err=True)
            raise typer.Exit(code=1) from exc
        except FileNotFoundError as exc:
            typer.echo(
                f"[ERROR] missing_file ({sess.id}): Slide source does not exist: {sess.slides.source}",
                err=True,
            )
            raise typer.Exit(code=1) from exc

        for fmt in formats:
            out_path = outputs[fmt]
            out_path.parent.mkdir(parents=True, exist_ok=True)
            cmd = [
                *marp_cmd,
                "--allow-local-files",
                f"--{fmt}",
                str(source_path),
                "-o",
                str(out_path),
            ]
            typer.echo(f"Compiling {sess.id} ({fmt}): {sess.slides.source} -> {out_path.relative_to(root)}")
            try:
                proc = _run_subprocess(cmd, cwd=root)
            except OSError as exc:
                typer.echo(
                    f"[ERROR] Failed to execute Marp for session '{sess.id}' ({fmt}): {exc}",
                    err=True,
                )
                raise typer.Exit(code=1) from exc

            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout or "").strip()
                msg = (
                    f"[ERROR] Marp exited with code {proc.returncode} for session "
                    f"'{sess.id}' ({fmt})."
                )
                if detail:
                    msg = f"{msg}\n{detail}"
                typer.echo(msg, err=True)
                raise typer.Exit(code=1)
            compiled_count += 1

    typer.echo(f"Compiled {compiled_count} slide artifact(s).")


def main() -> None:
    """Console script entry point."""
    app()


if __name__ == "__main__":
    main()
