"""Smoke tests for the initial PolyMD package skeleton."""

from typer.testing import CliRunner

from polymd import __version__
from polymd.cli import app

runner = CliRunner()


def test_version_is_defined() -> None:
    assert __version__ == "0.1.0"


def test_cli_help_lists_core_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for cmd in ("init", "validate", "serve", "build-slides"):
        assert cmd in result.stdout


def test_cli_version_flag() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout
