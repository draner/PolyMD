"""Command-line interface for PolyMD."""

from pathlib import Path
from typing import Annotated

import typer

from polymd import __version__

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


@app.command()
def init(
    target_dir: Annotated[
        Path,
        typer.Argument(help="Directory where the new course will be created."),
    ],
) -> None:
    """Scaffold a new PolyMD course repository with Forgejo and GitHub Marp CI workflows."""
    _not_implemented(f"init {target_dir}")


@app.command()
def validate(
    course_dir: Annotated[
        Path,
        typer.Argument(help="Path to a course directory containing course.yaml."),
    ],
) -> None:
    """Validate course.yaml, referenced paths, quiz syntax, and document frontmatter."""
    _not_implemented(f"validate {course_dir}")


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
