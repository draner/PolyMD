"""Command-line interface for PolyMD."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer

from polymd import __version__
from polymd.config import (
    ConfigError,
    CourseManifest,
    PathTraversalError,
    SlidesConfig,
    load_course_manifest,
    resolve_safe_path,
)
from polymd.markdown import (
    Diagnostic,
    DocumentParseError,
    FrontmatterError,
    parse_cohort_report,
    parse_collection,
    parse_lab,
    parse_lesson,
    parse_page,
    parse_quiz,
    parse_slides,
    parse_solution,
)

SCAFFOLD_ROOT = Path(__file__).resolve().parent / "templates_scaffold"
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


def _not_implemented(command: str) -> None:
    typer.echo(
        f"'{command}' is not yet implemented — tracked in the Forgejo backlog (dranerv/PolyMD).",
        err=True,
    )
    raise typer.Exit(code=1)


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
    lang_dir = SCAFFOLD_ROOT / normalized_lang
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
    typer.echo(f"Initialized PolyMD course ({normalized_lang}) at {target_dir}")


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


def _validate_manifest_documents(manifest: CourseManifest, course_root: Path) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    root = course_root.resolve()

    def check_lesson(rel: str) -> None:
        _run_validation_check(rel, lambda: parse_lesson(resolve_safe_path(root, rel), root).diagnostics, diagnostics)

    def check_solution(rel: str) -> None:
        _run_validation_check(rel, lambda: parse_solution(resolve_safe_path(root, rel), root).diagnostics, diagnostics)

    def check_lab(rel: str) -> None:
        _run_validation_check(rel, lambda: parse_lab(resolve_safe_path(root, rel), root).diagnostics, diagnostics)

    def check_quiz(rel: str) -> None:
        _run_validation_check(
            rel,
            lambda: parse_quiz(resolve_safe_path(root, rel), course_root=root, strict=False).diagnostics,
            diagnostics,
        )

    def check_page(rel: str) -> None:
        _run_validation_check(rel, lambda: parse_page(resolve_safe_path(root, rel), root).diagnostics, diagnostics)

    def check_collection(rel: str) -> None:
        _run_validation_check(
            rel,
            lambda: parse_collection(resolve_safe_path(root, rel), root, strict=False).diagnostics,
            diagnostics,
        )

    def check_reports(rel: str) -> None:
        _run_validation_check(
            rel,
            lambda: parse_cohort_report(resolve_safe_path(root, rel), root).diagnostics,
            diagnostics,
        )

    def check_slides(label: str, cfg: SlidesConfig) -> None:
        _run_validation_check(label, lambda: parse_slides(cfg, root).diagnostics, diagnostics)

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
        if session.lab is not None:
            check_lab(session.lab)
        if session.quiz is not None:
            check_quiz(session.quiz)
        if session.solution is not None:
            check_solution(session.solution)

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


@app.command()
def validate(
    course_dir: Annotated[
        Path,
        typer.Argument(help="Path to a course directory containing course.yaml."),
    ],
    strict: Annotated[
        bool,
        typer.Option("--strict", help="Treat warnings as validation errors (exit code 1)."),
    ] = False,
) -> None:
    """Validate course.yaml, referenced paths, quiz syntax, and document frontmatter."""
    if not course_dir.exists() or not course_dir.is_dir():
        typer.echo(f"[ERROR] Course directory does not exist: {course_dir}", err=True)
        raise typer.Exit(code=1)

    try:
        manifest = load_course_manifest(course_dir)
    except ConfigError as exc:
        typer.echo(f"[ERROR] invalid_course_manifest (course.yaml): {exc}", err=True)
        typer.echo("Validation failed: 1 error(s), 0 warning(s).")
        raise typer.Exit(code=1) from exc

    diagnostics = _validate_manifest_documents(manifest, course_dir)
    error_count = 0
    warning_count = 0
    for diag in diagnostics:
        location = f" ({diag.path})" if diag.path else ""
        if diag.line is not None:
            location = f" ({diag.path}:{diag.line})" if diag.path else f" (line {diag.line})"
        label = diag.severity.upper()
        line = f"[{label}] {diag.code}{location}: {diag.message}"
        if diag.severity == "error":
            error_count += 1
            typer.echo(line, err=True)
        else:
            warning_count += 1
            typer.echo(line)

    failed = error_count > 0 or (strict and warning_count > 0)
    status = "failed" if failed else "passed"
    typer.echo(f"Validation {status}: {error_count} error(s), {warning_count} warning(s).")
    if failed:
        raise typer.Exit(code=1)


@app.command()
def serve(
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Path to polymd.yaml."),
    ] = None,
    course: Annotated[
        Path | None,
        typer.Option("--course", help="Preview a single local course."),
    ] = None,
    host: Annotated[str, typer.Option("--host", help="Bind host.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Bind port.")] = 8000,
) -> None:
    """Start the PolyMD web server."""
    _not_implemented(f"serve (config={config}, course={course}, host={host}, port={port})")


@app.command("build-slides")
def build_slides(
    course_dir: Annotated[
        Path,
        typer.Argument(help="Path to a course directory containing slides."),
    ],
) -> None:
    """Compile Marp slide decks in a course directory to HTML and PDF."""
    _not_implemented(f"build-slides {course_dir}")


def main() -> None:
    """Console script entry point."""
    app()


if __name__ == "__main__":
    main()
