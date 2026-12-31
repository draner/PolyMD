"""Tests for Python Notebook config schemas (platform.python_runtime and course.yaml)."""

from __future__ import annotations

from pathlib import Path

import pytest

from polymd.config import (
    DEFAULT_PYODIDE_CDN_URL,
    ConfigValidationError,
    CourseManifest,
    PolymdConfig,
    PythonRuntimeConfig,
    load_platform_config,
)


def test_python_runtime_defaults_to_disabled() -> None:
    cfg = PolymdConfig()
    assert cfg.platform.python_runtime.mode == "disabled"
    assert cfg.platform.python_runtime.local_dir is None
    assert cfg.platform.python_runtime.resolved_local_dir is None
    assert cfg.platform.python_runtime.cdn_url is None
    assert cfg.platform.python_runtime.allow_pypi is False


def test_python_runtime_local_mode_requires_local_dir_and_resolves_relative_path(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="local_dir"):
        PythonRuntimeConfig(mode="local")

    cfg_file = tmp_path / "polymd.yaml"
    cfg_file.write_text(
        """platform:
  title: "Test"
  python_runtime:
    mode: "local"
    local_dir: "./runtime/pyodide"
courses: []
""",
        encoding="utf-8",
    )
    loaded = load_platform_config(cfg_file)
    rt = loaded.platform.python_runtime
    assert rt.mode == "local"
    assert rt.local_dir == "./runtime/pyodide"
    assert rt.resolved_local_dir == (tmp_path / "runtime" / "pyodide").resolve()
    assert rt.allow_pypi is False


def test_python_runtime_local_mode_accepts_absolute_dir(tmp_path: Path) -> None:
    abs_dir = (tmp_path / "opt" / "pyodide").resolve()
    cfg_file = tmp_path / "polymd.yaml"
    cfg_file.write_text(
        f"""platform:
  title: "Test"
  python_runtime:
    mode: "local"
    local_dir: "{abs_dir.as_posix()}"
courses: []
""",
        encoding="utf-8",
    )
    loaded = load_platform_config(cfg_file)
    assert loaded.platform.python_runtime.resolved_local_dir == abs_dir


def test_python_runtime_cdn_mode_defaults_pinned_url_and_allows_pypi() -> None:
    rt = PythonRuntimeConfig(mode="cdn")
    assert rt.cdn_url == DEFAULT_PYODIDE_CDN_URL
    assert rt.cdn_url is not None
    assert rt.cdn_url.startswith("https://")
    assert rt.cdn_url.endswith("/")
    assert rt.allow_pypi is False

    rt_custom = PythonRuntimeConfig(
        mode="cdn",
        cdn_url="https://mirror.university.example/pyodide/v0.27.5/full",
        allow_pypi=True,
    )
    assert rt_custom.cdn_url == "https://mirror.university.example/pyodide/v0.27.5/full/"
    assert rt_custom.allow_pypi is True


def test_python_runtime_rejects_invalid_combinations_and_extra_keys(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="allow_pypi"):
        PythonRuntimeConfig(mode="disabled", allow_pypi=True)

    with pytest.raises(ValueError, match="allow_pypi"):
        PythonRuntimeConfig(mode="local", local_dir="./rt", allow_pypi=True)

    with pytest.raises(ValueError, match="cdn_url"):
        PythonRuntimeConfig(mode="cdn", cdn_url="ftp://example.com/pyodide/")

    with pytest.raises(ValueError, match="cdn_url"):
        PythonRuntimeConfig(mode="cdn", cdn_url="   ")

    with pytest.raises(ValueError):
        PythonRuntimeConfig(mode="wasm")  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        PythonRuntimeConfig(mode="disabled", unknown_key="nope")  # type: ignore[call-arg]

    cfg_file = tmp_path / "bad.yaml"
    cfg_file.write_text(
        """platform:
  title: "Test"
  python_runtime:
    mode: "local"
courses: []
""",
        encoding="utf-8",
    )
    with pytest.raises(ConfigValidationError):
        load_platform_config(cfg_file)


def test_course_manifest_supports_notebooks_and_polymorphic_lab_solution() -> None:
    manifest = CourseManifest.model_validate(
        {
            "title": "Data Science",
            "notebooks": {"packages": ["numpy", "pandas>=2.0", "numpy"]},
            "sessions": [
                {
                    "id": "s1",
                    "title": "Markdown Lab",
                    "lab": "sessions/s1/lab.md",
                    "solution": "sessions/s1/solution.md",
                },
                {
                    "id": "s2",
                    "title": "Notebook Lab",
                    "lab": "sessions/s2/lab.ipynb",
                    "solution": "sessions/s2/solution.ipynb",
                },
                {
                    "id": "s3",
                    "title": "Extended Notebook Lab",
                    "lab": {
                        "notebook": "sessions/s3/lab.ipynb",
                        "instructions": "sessions/s3/instructions.md",
                        "packages": ["matplotlib", "pandas>=2.0"],
                        "files": ["sessions/s3/data/sample.csv"],
                    },
                    "solution": "sessions/s3/solution.ipynb",
                },
            ],
        }
    )

    s1, s2, s3 = manifest.sessions
    assert s1.configured_content_types() == ("lab", "solution")
    assert s1.lab_is_notebook() is False
    assert s1.lab_markdown_path() == "sessions/s1/lab.md"
    assert s1.lab_notebook_path() is None
    assert s1.solution_is_notebook() is False
    assert s1.solution_markdown_path() == "sessions/s1/solution.md"

    assert s2.configured_content_types() == ("lab", "solution")
    assert s2.lab_is_notebook() is True
    assert s2.lab_notebook_path() == "sessions/s2/lab.ipynb"
    assert s2.lab_markdown_path() is None
    assert s2.solution_is_notebook() is True
    assert s2.solution_notebook_path() == "sessions/s2/solution.ipynb"
    assert s2.solution_markdown_path() is None

    assert s3.configured_content_types() == ("lab", "solution")
    assert s3.lab_is_notebook() is True
    assert s3.lab_notebook_path() == "sessions/s3/lab.ipynb"
    assert s3.lab_markdown_path() == "sessions/s3/instructions.md"
    assert s3.lab_files() == ("sessions/s3/data/sample.csv",)
    assert manifest.merged_lab_packages(s3) == ("numpy", "pandas>=2.0", "matplotlib")


def test_course_manifest_rejects_traversal_dotfiles_and_invalid_packages() -> None:
    with pytest.raises(ValueError, match="traversal"):
        CourseManifest.model_validate(
            {
                "title": "Bad",
                "sessions": [{"id": "s1", "title": "T", "lab": "../secret.ipynb"}],
            }
        )

    with pytest.raises(ValueError, match="dotfile"):
        CourseManifest.model_validate(
            {
                "title": "Bad",
                "sessions": [{"id": "s1", "title": "T", "lab": "sessions/.secret.ipynb"}],
            }
        )

    with pytest.raises(ValueError, match="dotfile"):
        CourseManifest.model_validate(
            {
                "title": "Bad",
                "sessions": [
                    {
                        "id": "s1",
                        "title": "T",
                        "lab": {
                            "notebook": "sessions/s1/lab.ipynb",
                            "files": ["data/.env"],
                        },
                    }
                ],
            }
        )

    with pytest.raises(ValueError, match="dotfile"):
        CourseManifest.model_validate(
            {
                "title": "Bad",
                "sessions": [{"id": "s1", "title": "T", "solution": "sessions/.sol.ipynb"}],
            }
        )

    with pytest.raises(ValueError, match=r"\.ipynb"):
        CourseManifest.model_validate(
            {
                "title": "Bad",
                "sessions": [
                    {
                        "id": "s1",
                        "title": "T",
                        "lab": {"notebook": "sessions/s1/lab.md"},
                    }
                ],
            }
        )

    with pytest.raises(ValueError, match=r"\.md"):
        CourseManifest.model_validate(
            {
                "title": "Bad",
                "sessions": [
                    {
                        "id": "s1",
                        "title": "T",
                        "lab": {
                            "notebook": "sessions/s1/lab.ipynb",
                            "instructions": "sessions/s1/instructions.txt",
                        },
                    }
                ],
            }
        )

    for bad_pkg in ("numpy; rm -rf /", "https://evil.test/pkg.whl", "-e .", "../pkg", "   "):
        with pytest.raises(ValueError):
            CourseManifest.model_validate(
                {"title": "Bad", "notebooks": {"packages": [bad_pkg]}}
            )
