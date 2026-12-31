"""HTTP, i18n, and Python runner contract tests for Ticket #65 Pyodide Web Worker runtime."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from polymd.config import RuntimeSettings, load_platform_config
from polymd.i18n import load_catalog
from polymd.web import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_JS_DIR = REPO_ROOT / "src" / "polymd" / "web" / "static" / "js"
WORKER_CONTROLLER_JS = STATIC_JS_DIR / "notebook-worker-controller.js"
PYODIDE_WORKER_JS = STATIC_JS_DIR / "pyodide-worker.js"

EXPECTED_WORKER_STRING_KEYS = {
    "startPython",
    "statusLoadingPyodide",
    "statusInstallingPackages",
    "statusMountingFiles",
    "statusRestarting",
    "statusErrorInit",
    "runtimeNotInitialized",
    "inputUnsupported",
    "packageErrorLocal",
    "packageErrorPypiDisabled",
    "mountFileError",
}

EXPECTED_WORKER_I18N_KEYS = {
    "start_python",
    "status_loading_pyodide",
    "status_installing_packages",
    "status_mounting_files",
    "status_restarting",
    "status_error_init",
    "runtime_not_initialized",
    "input_unsupported",
    "package_error_local",
    "package_error_pypi_disabled",
    "mount_file_error",
}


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


def _extract_notebook_config(html: str) -> dict[str, Any]:
    match = re.search(
        r'<script\s+type="application/json"\s+data-notebook-config>(.*?)</script>',
        html,
        flags=re.DOTALL,
    )
    assert match is not None, "Missing <script type='application/json' data-notebook-config>"
    return json.loads(match.group(1))  # type: ignore[no-any-return]


def _assert_no_coop_coep(response: Any) -> None:
    lower_headers = {k.lower() for k in response.headers}
    assert "cross-origin-opener-policy" not in lower_headers
    assert "cross-origin-embedder-policy" not in lower_headers


def _make_worker_test_client(
    tmp_path: Path,
    *,
    runtime_yaml: str,
    lang: str = "en",
) -> TestClient:
    course_dir = tmp_path / "course"
    (course_dir / "s1" / "data").mkdir(parents=True, exist_ok=True)
    (course_dir / "s1" / "data" / "sample.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    _write_notebook(
        course_dir / "s1" / "lab.ipynb",
        [
            {
                "id": "c1",
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "source": "print('hello')\n",
                "outputs": [],
            }
        ],
    )
    (course_dir / "s2").mkdir(parents=True, exist_ok=True)
    (course_dir / "s2" / "lab.md").write_text("---\ntitle: Plain\n---\n\nText.\n", encoding="utf-8")
    (course_dir / "course.yaml").write_text(
        f"""schema_version: "1"
title: "Worker Course"
code: "WK-101"
language: "{lang}"
defaults:
  first_session_open: true
  unlock_all: true
notebooks:
  packages:
    - "numpy"
sessions:
  - id: "s1"
    title: "Notebook Session"
    lab:
      notebook: "s1/lab.ipynb"
      packages:
        - "matplotlib"
      files:
        - "s1/data/sample.csv"
  - id: "s2"
    title: "Classic Session"
    lab: "s2/lab.md"
""",
        encoding="utf-8",
    )
    cfg_path = tmp_path / "polymd.yaml"
    cfg_path.write_text(
        f"""platform:
  title: "PolyMD Worker"
  default_language: "{lang}"
  data_dir: "{(tmp_path / 'data').as_posix()}"
  sync_on_startup: false
{runtime_yaml}
courses:
  - slug: "wk"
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


def test_worker_i18n_keys_exist_with_fr_en_parity() -> None:
    en_nb = load_catalog("en")["notebook"]
    fr_nb = load_catalog("fr")["notebook"]
    missing_en = EXPECTED_WORKER_I18N_KEYS - set(en_nb.keys())
    missing_fr = EXPECTED_WORKER_I18N_KEYS - set(fr_nb.keys())
    assert not missing_en, f"Missing EN notebook i18n keys: {missing_en}"
    assert not missing_fr, f"Missing FR notebook i18n keys: {missing_fr}"
    for key in EXPECTED_WORKER_I18N_KEYS:
        assert isinstance(en_nb[key], str) and en_nb[key].strip()
        assert isinstance(fr_nb[key], str) and fr_nb[key].strip()


def test_session_pages_emit_worker_controller_conditionally_for_all_modes(
    tmp_path: Path,
) -> None:
    pyodide_dir = tmp_path / "pyodide"
    pyodide_dir.mkdir()

    cases = [
        ("disabled", '  python_runtime:\n    mode: "disabled"', None, None, False),
        (
            "local",
            f'  python_runtime:\n    mode: "local"\n    local_dir: "{pyodide_dir.as_posix()}"',
            "/runtime/pyodide/",
            "/static/js/pyodide-worker.js",
            False,
        ),
        (
            "cdn_no_pypi",
            (
                '  python_runtime:\n'
                '    mode: "cdn"\n'
                '    cdn_url: "https://cdn.example.invalid/pyodide/v0.27.5/full"\n'
                '    allow_pypi: false'
            ),
            "https://cdn.example.invalid/pyodide/v0.27.5/full/",
            "/static/js/pyodide-worker.js",
            False,
        ),
        (
            "cdn_pypi",
            (
                '  python_runtime:\n'
                '    mode: "cdn"\n'
                '    cdn_url: "https://cdn.example.invalid/pyodide/v0.27.5/full/"\n'
                '    allow_pypi: true'
            ),
            "https://cdn.example.invalid/pyodide/v0.27.5/full/",
            "/static/js/pyodide-worker.js",
            True,
        ),
    ]

    for name, runtime_yaml, expected_base, expected_worker, expected_pypi in cases:
        with _make_worker_test_client(tmp_path / name, runtime_yaml=runtime_yaml) as client:
            # Classic session must NOT load worker controller.
            classic_html = client.get("/c/wk/session/s2?tab=lab").text
            assert "/static/js/notebook-worker-controller.js" not in classic_html

            resp = client.get("/c/wk/session/s1?tab=lab")
            assert resp.status_code == 200
            _assert_no_coop_coep(resp)
            html = resp.text
            assert "<script>" not in html
            assert 'src="/static/js/notebook-worker-controller.js"' in html

            cfg = _extract_notebook_config(html)
            assert cfg["runtimeBaseUrl"] == expected_base
            assert cfg["workerUrl"] == expected_worker
            assert cfg["allowPypi"] is expected_pypi
            assert cfg["packages"] == ["numpy", "matplotlib"]
            assert cfg["files"] == [
                {
                    "path": "s1/data/sample.csv",
                    "url": "/c/wk/session/s1/notebook/lab/files/s1/data/sample.csv",
                }
            ]
            missing_strings = EXPECTED_WORKER_STRING_KEYS - set(cfg["strings"].keys())
            assert not missing_strings, f"[{name}] missing strings: {missing_strings}"

            if name == "disabled":
                assert "data-notebook-start" not in html
                assert not re.search(r'(?:src|href)=["\']https?://', html, flags=re.IGNORECASE)
            else:
                assert "data-notebook-start" in html
                assert "data-notebook-run-all" in html
                assert "data-notebook-restart" in html

            # French payload parity check.
            if name == "local":
                with _make_worker_test_client(
                    tmp_path / f"{name}_fr", runtime_yaml=runtime_yaml, lang="fr"
                ) as fr_client:
                    fr_html = fr_client.get("/c/wk/session/s1?tab=lab").text
                    fr_cfg = _extract_notebook_config(fr_html)
                    assert fr_cfg["strings"]["startPython"] != cfg["strings"]["startPython"]
                    assert "input()" in fr_cfg["strings"]["inputUnsupported"]


def test_worker_scripts_serve_cleanly_without_external_urls_or_coop_coep(
    tmp_path: Path,
) -> None:
    assert WORKER_CONTROLLER_JS.is_file(), "Missing notebook-worker-controller.js"
    assert PYODIDE_WORKER_JS.is_file(), "Missing pyodide-worker.js"

    for script_path in (WORKER_CONTROLLER_JS, PYODIDE_WORKER_JS):
        text = script_path.read_text(encoding="utf-8")
        urls = set(re.findall(r"https?://[^\s\"'`)]+", text))
        assert not urls, f"Unexpected external URLs in {script_path.name}: {urls}"
        assert "SharedArrayBuffer" not in text
        assert "Cross-Origin" not in text

    with _make_worker_test_client(
        tmp_path / "assets",
        runtime_yaml='  python_runtime:\n    mode: "disabled"',
    ) as client:
        for url in (
            "/static/js/notebook-worker-controller.js",
            "/static/js/pyodide-worker.js",
        ):
            resp = client.get(url)
            assert resp.status_code == 200
            assert "javascript" in resp.headers.get("content-type", "")
            _assert_no_coop_coep(resp)


def test_pyodide_worker_python_bootstrap_executes_correctly_in_cpython() -> None:
    import builtins
    import sys
    import types

    worker_source = PYODIDE_WORKER_JS.read_text(encoding="utf-8")
    match = re.search(
        r'/\* POLYMD_PYTHON_BOOTSTRAP_START \*/\s*const PYTHON_BOOTSTRAP = (`[\s\S]*?`);\s*/\* POLYMD_PYTHON_BOOTSTRAP_END \*/',
        worker_source,
    )
    assert match is not None, "Could not locate PYTHON_BOOTSTRAP block in pyodide-worker.js"
    py_code = match.group(1)[1:-1].replace("\\`", "`").replace("\\\\", "\\")

    saved_input = builtins.input
    try:
        ns: dict[str, Any] = {}
        exec(compile(py_code, "<pyodide-bootstrap>", "exec"), ns)  # noqa: S102
        ns["_polymd_configure"]("CUSTOM INPUT HINT")

        # 1. Multi-statement + last-expression repr.
        res = json.loads(ns["_polymd_run_cell"]("a = 20\nb = 22\na + b"))
        assert res["ok"] is True
        assert res["execution_count"] == 1
        assert res["result_data"] == {"text/plain": "42"}
        assert res["error"] is None

        # 2. Rich display (_repr_html_ / _repr_svg_ / _repr_png_).
        ns["_polymd_run_cell"](
            "class RichHtml:\n"
            "    def _repr_html_(self): return '<table><tr><td>ok</td></tr></table>'\n"
            "    def __repr__(self): return '<RichHtml>'\n"
            "class RichSvg:\n"
            "    def _repr_svg_(self): return '<svg><rect width=\"1\" height=\"1\"/></svg>'\n"
            "class RichPng:\n"
            "    def _repr_png_(self): return b'\\x89PNG'\n"
        )
        html_res = json.loads(ns["_polymd_run_cell"]("RichHtml()"))
        assert html_res["result_data"]["text/html"] == "<table><tr><td>ok</td></tr></table>"
        assert html_res["result_data"]["text/plain"] == "<RichHtml>"

        svg_res = json.loads(ns["_polymd_run_cell"]("RichSvg()"))
        assert svg_res["result_data"]["image/svg+xml"].startswith("<svg>")

        png_res = json.loads(ns["_polymd_run_cell"]("RichPng()"))
        assert png_res["result_data"]["image/png"] == "iVBORw=="

        # 3. Localized builtins.input override produces clear RuntimeError traceback.
        inp_res = json.loads(ns["_polymd_run_cell"]("name = input('Name? ')"))
        assert inp_res["ok"] is False
        assert inp_res["error"]["ename"] == "RuntimeError"
        assert inp_res["error"]["evalue"] == "CUSTOM INPUT HINT"
        assert any("RuntimeError: CUSTOM INPUT HINT" in line for line in inp_res["error"]["traceback"])

        # 4. Matplotlib figure capture hook (via fake sys.modules entry).
        closed: list[str] = []
        fake_fig = types.SimpleNamespace(
            savefig=lambda buf, format="png", bbox_inches=None: buf.write(b"FAKEPNG")
        )
        fake_plt = types.ModuleType("matplotlib.pyplot")
        fake_plt.get_fignums = lambda: [1]  # type: ignore[attr-defined]
        fake_plt.figure = lambda num: fake_fig  # type: ignore[attr-defined]
        fake_plt.close = lambda target: closed.append(str(target))  # type: ignore[attr-defined]
        fake_mpl = types.ModuleType("matplotlib")
        fake_mpl.pyplot = fake_plt  # type: ignore[attr-defined]
        prev_mpl = sys.modules.get("matplotlib")
        prev_plt = sys.modules.get("matplotlib.pyplot")
        sys.modules["matplotlib"] = fake_mpl
        sys.modules["matplotlib.pyplot"] = fake_plt
        try:
            fig_res = json.loads(ns["_polymd_run_cell"]("x = 1"))
            assert fig_res["ok"] is True
            assert len(fig_res["displays"]) == 1
            assert fig_res["displays"][0]["image/png"] == "RkFLRVBORw=="
            assert closed == ["all"]
        finally:
            if prev_mpl is None:
                sys.modules.pop("matplotlib", None)
            else:
                sys.modules["matplotlib"] = prev_mpl
            if prev_plt is None:
                sys.modules.pop("matplotlib.pyplot", None)
            else:
                sys.modules["matplotlib.pyplot"] = prev_plt
    finally:
        builtins.input = saved_input

