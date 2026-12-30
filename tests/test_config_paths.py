"""Tests for safe relative path validation and filesystem confinement."""

from __future__ import annotations

from pathlib import Path

import pytest

from polymd.config.exceptions import PathTraversalError
from polymd.config.paths import resolve_safe_path, validate_relative_path


class TestValidateRelativePath:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (".", "."),
            ("course.yaml", "course.yaml"),
            ("sessions/01-intro/lesson.md", "sessions/01-intro/lesson.md"),
            ("  docs/guide.md  ", "docs/guide.md"),
            (r"sessions\01-intro\lesson.md", "sessions/01-intro/lesson.md"),
            ("./subdir/file.md", "./subdir/file.md"),
            ("assets/my..file.png", "assets/my..file.png"),
        ],
    )
    def test_accepts_valid_relative_paths(self, raw: str, expected: str) -> None:
        assert validate_relative_path(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "   ",
            "..",
            "../secret.txt",
            "sessions/../../etc/passwd",
            r"..\secret.txt",
            r"sessions\..\secret.txt",
            "/etc/passwd",
            "\\windows\\system32",
            r"\\server\share\course",
            r"C:\Users\secret",
            "C:/Users/secret",
            "C:relative_on_drive",
            "valid/file\x00.md",
        ],
    )
    def test_rejects_invalid_or_escaping_paths(self, raw: str) -> None:
        with pytest.raises(ValueError):
            validate_relative_path(raw)


class TestResolveSafePath:
    def test_resolves_root_and_nested_relative_paths(self, tmp_path: Path) -> None:
        root = tmp_path / "course"
        nested = root / "sessions" / "01"
        nested.mkdir(parents=True)
        lesson = nested / "lesson.md"
        lesson.write_text("# Hello", encoding="utf-8")

        assert resolve_safe_path(root, ".") == root.resolve()
        assert resolve_safe_path(root, "sessions/01/lesson.md") == lesson.resolve()
        assert resolve_safe_path(root, Path("sessions/01/lesson.md"), must_exist=True) == (
            lesson.resolve()
        )

    def test_allows_nonexistent_path_when_must_exist_is_false(self, tmp_path: Path) -> None:
        root = tmp_path / "course"
        root.mkdir()

        resolved = resolve_safe_path(root, "future/file.md")
        assert resolved == (root / "future" / "file.md").resolve()

    def test_raises_file_not_found_when_must_exist_is_true(self, tmp_path: Path) -> None:
        root = tmp_path / "course"
        root.mkdir()

        with pytest.raises(FileNotFoundError):
            resolve_safe_path(root, "missing.md", must_exist=True)

    @pytest.mark.parametrize(
        "candidate",
        [
            "../outside.txt",
            "sessions/../../outside.txt",
            r"..\outside.txt",
            "/etc/passwd",
            r"\windows\system32",
            r"\\server\share\file.md",
            r"C:\secret.txt",
            "C:/secret.txt",
            "sessions/file\x00.md",
            "   ",
            "",
        ],
    )
    def test_rejects_traversal_absolute_and_null_candidates(
        self, tmp_path: Path, candidate: str
    ) -> None:
        root = tmp_path / "course"
        root.mkdir()

        with pytest.raises(PathTraversalError):
            resolve_safe_path(root, candidate)

    def test_rejects_symlink_escape_outside_root(self, tmp_path: Path) -> None:
        root = tmp_path / "course"
        root.mkdir()
        outside = tmp_path / "secret.txt"
        outside.write_text("top secret", encoding="utf-8")
        link = root / "escape.txt"
        try:
            link.symlink_to(outside)
        except OSError as exc:
            pytest.skip(f"OS denied symlink creation: {exc}")

        with pytest.raises(PathTraversalError):
            resolve_safe_path(root, "escape.txt")

    def test_rejects_directory_symlink_escape_outside_root(self, tmp_path: Path) -> None:
        root = tmp_path / "course"
        root.mkdir()
        outside_dir = tmp_path / "outside_dir"
        outside_dir.mkdir()
        (outside_dir / "data.md").write_text("secret", encoding="utf-8")
        link_dir = root / "linked"
        try:
            link_dir.symlink_to(outside_dir, target_is_directory=True)
        except OSError as exc:
            pytest.skip(f"OS denied directory symlink creation: {exc}")

        with pytest.raises(PathTraversalError):
            resolve_safe_path(root, "linked/data.md")

    def test_allows_symlink_pointing_inside_root(self, tmp_path: Path) -> None:
        root = tmp_path / "course"
        root.mkdir()
        target = root / "real.md"
        target.write_text("inside", encoding="utf-8")
        link = root / "alias.md"
        try:
            link.symlink_to(target)
        except OSError as exc:
            pytest.skip(f"OS denied symlink creation: {exc}")

        assert resolve_safe_path(root, "alias.md") == target.resolve()
