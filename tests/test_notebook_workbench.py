"""Tests for Ticket #64 interactive notebook workbench assets, conditional loading, and markup."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from polymd.config import RuntimeSettings, load_platform_config
from polymd.web import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent
VENDOR_CM_DIR = REPO_ROOT / "src" / "polymd" / "web" / "static" / "vendor" / "codemirror"

NOTEBOOK_ASSET_SUBSTRINGS = (
    "/static/vendor/codemirror/codemirror.min.js",
    "/static/js/notebook-state.js",
    "/static/js/notebook-sanitizer.js",
    "/static/js/notebook-persistence.js",
    "/static/js/notebook-workbench.js",
)


def _write_notebook(path: Path, cells: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {
                "name": "python3",
                "display_name": "Python 3",
                "language": "python",
            }
        },
        "cells": cells,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _make_workbench_client(tmp_path: Path, *, mode: str = "disabled", lang: str = "en") -> TestClient:
    course_dir = tmp_path / "course"
    course_dir.mkdir(parents=True, exist_ok=True)
    _write_notebook(
        course_dir / "s1" / "lab.ipynb",
        [
            {
                "id": "md-1",
                "cell_type": "markdown",
                "metadata": {"editable": False, "deletable": False},
                "source": "# Workbench Lab\n\nTry editing the code below.\n",
            },
            {
                "id": "code-locked",
                "cell_type": "code",
                "execution_count": 1,
                "metadata": {"editable": False, "deletable": False},
                "source": "DATA = [1, 2, 3]\n",
                "outputs": [],
            },
            {
                "id": "code-open",
                "cell_type": "code",
                "execution_count": None,
                "metadata": {"editable": True, "deletable": True},
                "source": "sum(DATA)\n",
                "outputs": [],
            },
        ],
    )
    _write_notebook(
        course_dir / "s1" / "solution.ipynb",
        [
            {
                "id": "sol-1",
                "cell_type": "code",
                "execution_count": 1,
                "metadata": {},
                "source": "print(sum(DATA))\n",
                "outputs": [],
            }
        ],
    )
    (course_dir / "s2").mkdir(parents=True, exist_ok=True)
    (course_dir / "s2" / "lesson.md").write_text("# Plain Lesson\n\nNo notebook here.\n", encoding="utf-8")
    (course_dir / "s2" / "lab.md").write_text("---\ntitle: Classic Lab\n---\n\nJust markdown.\n", encoding="utf-8")

    (course_dir / "course.yaml").write_text(
        f"""schema_version: "1"
title: "Workbench Course"
code: "WB-101"
language: "{lang}"
defaults:
  first_session_open: true
  unlock_all: true
sessions:
  - id: "s1"
    title: "Notebook Session"
    lab: "s1/lab.ipynb"
    solution: "s1/solution.ipynb"
  - id: "s2"
    title: "Classic Session"
    lesson: "s2/lesson.md"
    lab: "s2/lab.md"
""",
        encoding="utf-8",
    )

    runtime_yaml = '    mode: "disabled"'
    if mode == "local":
        rt_dir = tmp_path / "pyodide"
        rt_dir.mkdir(parents=True, exist_ok=True)
        runtime_yaml = f"""    mode: "local"
    local_dir: "{rt_dir.as_posix()}" """

    cfg_path = tmp_path / "polymd.yaml"
    cfg_path.write_text(
        f"""platform:
  title: "PolyMD WB"
  default_language: "{lang}"
  data_dir: "{(tmp_path / 'data').as_posix()}"
  sync_on_startup: false
  python_runtime:
{runtime_yaml}
courses:
  - slug: "wb"
    listed: true
    source:
      type: "local"
      path: "{course_dir.as_posix()}"
    access:
      mode: "public"
""",
        encoding="utf-8",
    )
    settings = RuntimeSettings(
        env="development",
        admin_key="admin-test",
        auth_secret_key="0123456789abcdef0123456789abcdef",
        cookie_secure=False,
        database_url=f"sqlite:///{(tmp_path / 'data' / 'test.db').as_posix()}",
    )
    return TestClient(create_app(load_platform_config(cfg_path), settings, run_startup_sync=False))


def test_vendored_codemirror_assets_and_mit_license_serve_cleanly(tmp_path: Path) -> None:
    bundle_path = VENDOR_CM_DIR / "codemirror.min.js"
    license_path = VENDOR_CM_DIR / "LICENSE-MIT.txt"
    assert bundle_path.is_file(), "Missing vendored codemirror.min.js"
    assert license_path.is_file(), "Missing CodeMirror MIT license notice"

    bundle_text = bundle_path.read_text(encoding="utf-8")
    assert "PolyMDCodeMirror" in bundle_text
    assert bundle_path.stat().st_size > 10_000

    # Zero external CDN URLs (only XML SVG namespace URI is permitted).
    urls = set(re.findall(r"https?://[^\s\"'`)]+", bundle_text))
    assert urls <= {"http://www.w3.org/2000/svg"}, f"Unexpected external URLs in bundle: {urls}"

    license_text = license_path.read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "@codemirror/lang-python" in license_text

    # Ensure no Node build artifacts leaked into repo root or static dir.
    assert not (REPO_ROOT / "package.json").exists()
    assert not (REPO_ROOT / "node_modules").exists()
    assert not (VENDOR_CM_DIR / "package.json").exists()
    assert not (VENDOR_CM_DIR / "node_modules").exists()

    with _make_workbench_client(tmp_path) as client:
        for asset in (
            "/static/vendor/codemirror/codemirror.min.js",
            "/static/vendor/codemirror/LICENSE-MIT.txt",
            "/static/js/notebook-state.js",
            "/static/js/notebook-sanitizer.js",
            "/static/js/notebook-persistence.js",
            "/static/js/notebook-workbench.js",
        ):
            resp = client.get(asset)
            assert resp.status_code == 200, f"Asset failed to serve: {asset}"


def test_notebook_assets_load_conditionally_only_on_notebook_pages(tmp_path: Path) -> None:
    with _make_workbench_client(tmp_path, mode="local") as client:
        for non_nb_path in (
            "/",
            "/login",
            "/c/wb",
            "/c/wb/session/s2?tab=lesson",
            "/c/wb/session/s2?tab=lab",
            "/does-not-exist",
        ):
            html = client.get(non_nb_path).text
            for asset in NOTEBOOK_ASSET_SUBSTRINGS:
                assert asset not in html, f"Unexpected notebook asset {asset} on {non_nb_path}"

        for nb_path in (
            "/c/wb/session/s1?tab=lab",
            "/c/wb/session/s1?tab=solution",
        ):
            html = client.get(nb_path).text
            assert "<script>" not in html
            for asset in NOTEBOOK_ASSET_SUBSTRINGS:
                assert f'src="{asset}"' in html, f"Missing notebook asset {asset} on {nb_path}"
            assert not re.search(r'(?:src|href)=["\']https?://', html, flags=re.IGNORECASE)

            # Ensure workbench DOM contracts are rendered.
            assert 'role="group"' in html
            assert 'role="toolbar"' not in html
            assert '<p class="sas-nb-keyboard-hint">' in html
            assert 'class="sas-nb-keyboard-hint" aria-hidden="true"' not in html
            assert "data-notebook-conflict-banner" in html
            assert "data-notebook-export-draft" in html
            assert "data-notebook-load-new" in html
            assert "data-notebook-live" in html
            assert 'aria-live="polite"' in html
            assert "data-notebook-reset-dialog" in html
            assert "data-notebook-add-cell" in html
            assert "data-notebook-clear-outputs" in html
            assert "data-notebook-reset" in html
            assert "data-notebook-export" in html
            assert "data-cell-reset" in html
            assert "data-cell-delete" in html
            assert "data-cell-run" in html
            assert "sas-app-main--notebook" in html
            assert "sas-reader-grid--notebook" in html
            assert "sas-doc-article--notebook" in html

        classic_html = client.get("/c/wb/session/s2?tab=lab").text
        assert "sas-app-main--notebook" not in classic_html
        assert "sas-reader-grid--notebook" not in classic_html
        assert "sas-doc-article--notebook" not in classic_html

    components_css = (
        REPO_ROOT / "src" / "polymd" / "web" / "static" / "css" / "components.css"
    ).read_text(encoding="utf-8")
    assert re.search(
        r"\.sas-notebook-toolbar\s*\{[^}]*position:\s*sticky;",
        components_css,
        flags=re.DOTALL,
    )
    assert re.search(
        r"\.sas-btn:disabled\s*\{[^}]*cursor:\s*not-allowed;",
        components_css,
        flags=re.DOTALL,
    )
    disabled_block = re.search(r"\.sas-btn:disabled\s*\{([^}]*)\}", components_css)
    assert disabled_block is not None and "cursor: wait" not in disabled_block.group(1)
    assert re.search(
        r'\.sas-btn\[aria-busy="true"\]\s*\{[^}]*cursor:\s*wait;',
        components_css,
        flags=re.DOTALL,
    )
    assert components_css.index(".sas-btn:disabled {") < components_css.index(
        '.sas-btn[aria-busy="true"] {'
    )


    with _make_workbench_client(tmp_path / "disabled-check", mode="disabled", lang="en") as client:
        disabled_html = client.get("/c/wb/session/s1?tab=lab").text
        assert "sas-nb-keyboard-hint" not in disabled_html
        assert "data-notebook-clear-outputs" not in disabled_html
        assert 'role="toolbar"' not in disabled_html


def test_notebook_workbench_payload_strings_exist_in_en_and_fr(tmp_path: Path) -> None:
    expected_keys = {
        "cellCountOne",
        "cellCountMany",
        "addCell",
        "deleteCell",
        "resetCell",
        "resetNotebook",
        "clearOutputs",
        "outputsCleared",
        "resetConfirmTitle",
        "resetConfirmBody",
        "resetConfirmCancel",
        "resetConfirmAction",
        "resetCellConfirmTitle",
        "resetCellConfirmBody",
        "resetCellConfirmAction",
        "exportNotebook",
        "exportDraft",
        "conflictTitle",
        "conflictBody",
        "conflictLoadNew",
        "conflictLoadedNew",
        "runCell",
        "runAll",
        "restartKernel",
        "statusIdle",
        "statusLoading",
        "statusReady",
        "statusRunning",
        "statusError",
        "runtimeNotInitialized",
        "editorLabel",
        "temporaryCell",
        "escapeHint",
    }

    for lang in ("en", "fr"):
        with _make_workbench_client(tmp_path / lang, mode="local", lang=lang) as client:
            html = client.get("/c/wb/session/s1?tab=lab").text
            match = re.search(
                r'<script\s+type="application/json"\s+data-notebook-config>(.*?)</script>',
                html,
                flags=re.DOTALL,
            )
            assert match is not None
            cfg = json.loads(match.group(1))
            strings = cfg["strings"]
            missing = expected_keys - set(strings.keys())
            assert not missing, f"[{lang}] missing notebook config strings: {missing}"
            for key in expected_keys:
                assert isinstance(strings[key], str) and strings[key].strip()
            if lang == "fr":
                assert "cellule" in strings["cellCountOne"].lower()
                assert "cellules" in strings["cellCountMany"].lower()
                assert strings["conflictLoadedNew"] != strings["notebookResetDone"]
