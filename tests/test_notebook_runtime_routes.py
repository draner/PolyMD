"""HTTP security and contract tests for Pyodide runtime assets, mounted files[], and payloads."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from polymd.config import RuntimeSettings, load_platform_config
from polymd.web import create_app


def _write_notebook(path: Path, cells: list[dict[str, Any]]) -> bytes:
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
    raw = json.dumps(payload, indent=2).encode("utf-8")
    path.write_bytes(raw)
    return raw


def _extract_notebook_config(html: str) -> dict[str, Any]:
    match = re.search(
        r'<script\s+type="application/json"\s+data-notebook-config>(.*?)</script>',
        html,
        flags=re.DOTALL,
    )
    assert match is not None, "Missing <script type='application/json' data-notebook-config>"
    return json.loads(match.group(1))  # type: ignore[no-any-return]


def _make_runtime_app(
    tmp_path: Path,
    *,
    runtime_yaml: str,
    access_mode: str = "public",
    unlock_all: bool = True,
    course_dir: Path | None = None,
) -> tuple[TestClient, Path]:
    resolved_course = course_dir if course_dir is not None else tmp_path / "course"
    if not (resolved_course / "course.yaml").exists():
        resolved_course.mkdir(parents=True, exist_ok=True)
        _write_notebook(
            resolved_course / "s1" / "lab.ipynb",
            [
                {
                    "id": "c1",
                    "cell_type": "markdown",
                    "metadata": {},
                    "source": "# Lab 1\n",
                }
            ],
        )
        _write_notebook(
            resolved_course / "s1" / "solution.ipynb",
            [
                {
                    "id": "s1-sol",
                    "cell_type": "markdown",
                    "metadata": {},
                    "source": "# Solution 1\n",
                }
            ],
        )
        (resolved_course / "course.yaml").write_text(
            f"""schema_version: "1"
title: "Runtime Test Course"
code: "RT-101"
language: "en"
defaults:
  first_session_open: true
  unlock_all: {"true" if unlock_all else "false"}
notebooks:
  packages:
    - "numpy"
sessions:
  - id: "s1"
    title: "Session 1"
    lab: "s1/lab.ipynb"
    solution: "s1/solution.ipynb"
""",
            encoding="utf-8",
        )

    access_yaml = '      mode: "public"'
    if access_mode == "password":
        access_yaml = """      mode: "password"
      student_password_env: "RT_STUDENT_PW"
      demo_password_env: "RT_DEMO_PW"
      teacher_password_env: "RT_TEACHER_PW" """

    cfg_path = tmp_path / "polymd.yaml"
    cfg_path.write_text(
        f"""platform:
  title: "PolyMD RT"
  default_language: "en"
  data_dir: "{(tmp_path / 'data').as_posix()}"
  sync_on_startup: false
{runtime_yaml}
courses:
  - slug: "rt-course"
    listed: true
    source:
      type: "local"
      path: "{resolved_course.as_posix()}"
    access:
{access_yaml}
""",
        encoding="utf-8",
    )
    settings = RuntimeSettings(
        env="development",
        admin_key="admin-key-test",
        auth_secret_key="0123456789abcdef0123456789abcdef",
        cookie_secure=False,
        database_url=f"sqlite:///{(tmp_path / 'data' / 'test.db').as_posix()}",
    )
    app = create_app(load_platform_config(cfg_path), settings, run_startup_sync=False)
    return TestClient(app), resolved_course


def _assert_no_coop_coep(response: Any) -> None:
    lower_headers = {k.lower() for k in response.headers}
    assert "cross-origin-opener-policy" not in lower_headers
    assert "cross-origin-embedder-policy" not in lower_headers


@pytest.mark.parametrize(
    "runtime_yaml",
    [
        '  python_runtime:\n    mode: "disabled"',
        '  python_runtime:\n    mode: "cdn"\n    cdn_url: "https://cdn.example.invalid/pyodide/v0.27.5/full/"',
    ],
)
def test_runtime_pyodide_route_returns_404_when_mode_is_not_local(
    tmp_path: Path,
    runtime_yaml: str,
) -> None:
    client, _ = _make_runtime_app(tmp_path, runtime_yaml=runtime_yaml)
    with client:
        resp = client.get("/runtime/pyodide/pyodide.js")
        assert resp.status_code == 404
        _assert_no_coop_coep(resp)


def test_runtime_pyodide_route_serves_local_assets_with_mime_and_cache_headers(
    tmp_path: Path,
) -> None:
    pyodide_dir = tmp_path / "pyodide"
    pyodide_dir.mkdir()
    (pyodide_dir / "pyodide.asm.wasm").write_bytes(b"\x00asm\x01\x00\x00\x00")
    (pyodide_dir / "pyodide.js").write_text("export const loadPyodide = () => {};\n", encoding="utf-8")
    (pyodide_dir / "pyodide.mjs").write_text("export default {};\n", encoding="utf-8")
    (pyodide_dir / "pyodide-lock.json").write_text('{"info": {}}', encoding="utf-8")
    wheels_dir = pyodide_dir / "wheels"
    wheels_dir.mkdir()
    (wheels_dir / "demo-1.0.0-py3-none-any.whl").write_bytes(b"PK\x03\x04wheel")

    client, _ = _make_runtime_app(
        tmp_path,
        runtime_yaml=f'  python_runtime:\n    mode: "local"\n    local_dir: "{pyodide_dir.as_posix()}"',
    )
    with client:
        wasm_resp = client.get("/runtime/pyodide/pyodide.asm.wasm")
        assert wasm_resp.status_code == 200
        assert wasm_resp.headers["content-type"].startswith("application/wasm")
        assert wasm_resp.content == b"\x00asm\x01\x00\x00\x00"
        assert "max-age=" in wasm_resp.headers.get("cache-control", "")
        assert wasm_resp.headers.get("x-content-type-options") == "nosniff"
        _assert_no_coop_coep(wasm_resp)

        js_resp = client.get("/runtime/pyodide/pyodide.js")
        assert js_resp.status_code == 200
        assert js_resp.headers["content-type"].startswith("text/javascript")
        assert "max-age=" in js_resp.headers.get("cache-control", "")
        _assert_no_coop_coep(js_resp)

        mjs_resp = client.get("/runtime/pyodide/pyodide.mjs")
        assert mjs_resp.status_code == 200
        assert mjs_resp.headers["content-type"].startswith("text/javascript")

        json_resp = client.get("/runtime/pyodide/pyodide-lock.json")
        assert json_resp.status_code == 200
        assert json_resp.headers["content-type"].startswith("application/json")

        whl_resp = client.get("/runtime/pyodide/wheels/demo-1.0.0-py3-none-any.whl")
        assert whl_resp.status_code == 200
        assert whl_resp.content == b"PK\x03\x04wheel"


def _try_symlink(link_path: Path, target_path: Path) -> bool:
    try:
        os.symlink(target_path, link_path)
    except (OSError, NotImplementedError):
        return False
    return True


def test_runtime_pyodide_route_enforces_confinement_and_rejects_dotfiles_and_traversal(
    tmp_path: Path,
) -> None:
    secret_outside = tmp_path / "secret.txt"
    secret_outside.write_text("top-secret", encoding="utf-8")

    pyodide_dir = tmp_path / "pyodide"
    (pyodide_dir / "sub").mkdir(parents=True)
    (pyodide_dir / ".env").write_text("SECRET=1", encoding="utf-8")
    (pyodide_dir / "sub" / ".hidden").write_text("hidden", encoding="utf-8")
    (pyodide_dir / ".git").mkdir()
    (pyodide_dir / ".git" / "config").write_text("[core]", encoding="utf-8")
    (pyodide_dir / "ok.js").write_text("ok", encoding="utf-8")

    has_escape_link = _try_symlink(pyodide_dir / "escape.js", secret_outside)
    has_dotfile_link = _try_symlink(pyodide_dir / "dotlink.js", pyodide_dir / ".env")

    client, _ = _make_runtime_app(
        tmp_path,
        runtime_yaml=f'  python_runtime:\n    mode: "local"\n    local_dir: "{pyodide_dir.as_posix()}"',
    )
    with client:
        for bad_path in (
            "%2e%2e/secret.txt",
            "sub/%2e%2e/%2e%2e/secret.txt",
            "%252e%252e/secret.txt",
            "..%5csecret.txt",
            ".env",
            "sub/.hidden",
            ".git/config",
        ):
            resp = client.get(f"/runtime/pyodide/{bad_path}")
            assert resp.status_code == 403, f"Expected 403 for {bad_path!r}, got {resp.status_code}"

        if has_escape_link:
            assert client.get("/runtime/pyodide/escape.js").status_code == 403
        if has_dotfile_link:
            assert client.get("/runtime/pyodide/dotlink.js").status_code == 403

        assert client.get("/runtime/pyodide/missing.js").status_code == 404
        assert client.get("/runtime/pyodide/sub").status_code == 404
        assert client.get("/runtime/pyodide/ok.js").status_code == 200


def _make_mounted_files_course(
    tmp_path: Path,
    *,
    access_mode: str = "password",
    unlock_all: bool = False,
) -> tuple[TestClient, Path]:
    course_dir = tmp_path / "course"
    (course_dir / "s1" / "data").mkdir(parents=True)
    (course_dir / "s1" / "data" / "sample.csv").write_text(
        "x,y\n1,2\n", encoding="utf-8", newline="\n"
    )
    (course_dir / "s1" / "undeclared.txt").write_text("private", encoding="utf-8")
    (course_dir / "s1" / ".env").write_text("KEY=1", encoding="utf-8")
    (course_dir / ".git").mkdir()
    (course_dir / ".git" / "config").write_text("[core]", encoding="utf-8")
    (course_dir / "s2" / "data").mkdir(parents=True)
    (course_dir / "s2" / "data" / "locked.csv").write_text(
        "a,b\n3,4\n", encoding="utf-8", newline="\n"
    )
    (course_dir / "s3").mkdir(parents=True)
    (course_dir / "s3" / "lab.md").write_text("---\ntitle: Classic\n---\nBody\n", encoding="utf-8")

    _write_notebook(
        course_dir / "s1" / "lab.ipynb",
        [{"id": "s1-c1", "cell_type": "markdown", "metadata": {}, "source": "# S1 Lab\n"}],
    )
    _write_notebook(
        course_dir / "s1" / "solution.ipynb",
        [{"id": "s1-sol", "cell_type": "markdown", "metadata": {}, "source": "# S1 Sol\n"}],
    )
    _write_notebook(
        course_dir / "s2" / "lab.ipynb",
        [{"id": "s2-c1", "cell_type": "markdown", "metadata": {}, "source": "# S2 Lab\n"}],
    )

    (course_dir / "course.yaml").write_text(
        f"""schema_version: "1"
title: "Files Test Course"
code: "FT-101"
language: "en"
defaults:
  first_session_open: true
  unlock_all: {"true" if unlock_all else "false"}
sessions:
  - id: "s1"
    title: "Session 1"
    lab:
      notebook: "s1/lab.ipynb"
      files:
        - "s1/data/sample.csv"
        - "s1/data/missing.csv"
        - "s1/escape.csv"
        - "s1/dotlink.csv"
    solution: "s1/solution.ipynb"
  - id: "s2"
    title: "Session 2"
    lab:
      notebook: "s2/lab.ipynb"
      files:
        - "s2/data/locked.csv"
  - id: "s3"
    title: "Session 3"
    lab: "s3/lab.md"
""",
        encoding="utf-8",
    )
    client, _ = _make_runtime_app(
        tmp_path,
        runtime_yaml='  python_runtime:\n    mode: "disabled"',
        access_mode=access_mode,
        unlock_all=unlock_all,
        course_dir=course_dir,
    )
    return client, course_dir


def test_mounted_files_route_enforces_access_mode_drip_role_and_declared_list(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RT_STUDENT_PW", "stud-pw")
    monkeypatch.setenv("RT_DEMO_PW", "demo-pw")
    monkeypatch.setenv("RT_TEACHER_PW", "teach-pw")
    monkeypatch.setenv("POLYMD_ADMIN_KEY", "admin-key-test")
    client, _ = _make_mounted_files_course(tmp_path, access_mode="password", unlock_all=False)
    with client:
        # Unauthenticated redirects to login.
        unauth = client.get(
            "/c/rt-course/session/s1/notebook/lab/files/s1/data/sample.csv",
            follow_redirects=False,
        )
        assert unauth.status_code == 303
        assert "/c/rt-course/login" in unauth.headers["location"]

        # Log in as student.
        assert (
            client.post(
                "/c/rt-course/login", data={"password": "stud-pw"}, follow_redirects=False
            ).status_code
            == 303
        )

        # Invalid role -> 404.
        assert (
            client.get(
                "/c/rt-course/session/s1/notebook/lesson/files/s1/data/sample.csv"
            ).status_code
            == 404
        )
        # Unknown session -> 404.
        assert (
            client.get(
                "/c/rt-course/session/missing/notebook/lab/files/s1/data/sample.csv"
            ).status_code
            == 404
        )
        # Classic Markdown session -> 404.
        assert (
            client.get(
                "/c/rt-course/session/s3/notebook/lab/files/s1/data/sample.csv"
            ).status_code
            == 404
        )

        # Unlocked s1 lab declared file -> 200.
        ok = client.get("/c/rt-course/session/s1/notebook/lab/files/s1/data/sample.csv")
        assert ok.status_code == 200
        assert ok.text == "x,y\n1,2\n"
        assert ok.headers["content-type"].startswith("text/csv")
        _assert_no_coop_coep(ok)

        # Undeclared file -> 403.
        assert (
            client.get(
                "/c/rt-course/session/s1/notebook/lab/files/s1/undeclared.txt"
            ).status_code
            == 403
        )

        # Drip-locked s2 lab -> 403 for student.
        assert (
            client.get(
                "/c/rt-course/session/s2/notebook/lab/files/s2/data/locked.csv"
            ).status_code
            == 403
        )

        # Drip-locked s1 solution -> 403 for student.
        assert (
            client.get(
                "/c/rt-course/session/s1/notebook/solution/files/s1/data/sample.csv"
            ).status_code
            == 403
        )

        # Demo bypasses Drip for locked s2 lab.
        client.post("/c/rt-course/login", data={"password": "demo-pw"}, follow_redirects=False)
        demo_ok = client.get("/c/rt-course/session/s2/notebook/lab/files/s2/data/locked.csv")
        assert demo_ok.status_code == 200
        assert demo_ok.text == "a,b\n3,4\n"

        # Unlocked s1 solution inherits session lab files[] and packages for teacher.
        client.post("/c/rt-course/login", data={"password": "teach-pw"}, follow_redirects=False)
        assert (
            client.get("/c/rt-course/session/s2/notebook/lab/files/s2/data/locked.csv").status_code
            == 200
        )
        sol_file_ok = client.get(
            "/c/rt-course/session/s1/notebook/solution/files/s1/data/sample.csv"
        )
        assert sol_file_ok.status_code == 200
        assert sol_file_ok.text == "x,y\n1,2\n"
        assert (
            client.get(
                "/c/rt-course/session/s1/notebook/solution/files/s1/undeclared.txt"
            ).status_code
            == 403
        )

        # Super-admin bypasses Drip on a fresh client.
        client.get("/logout?all=1", follow_redirects=False)
        assert (
            client.post("/login", data={"password": "admin-key-test"}, follow_redirects=False).status_code
            == 303
        )
        assert (
            client.get("/c/rt-course/session/s2/notebook/lab/files/s2/data/locked.csv").status_code
            == 200
        )


def test_mounted_files_route_enforces_confinement_and_missing_declared_file(
    tmp_path: Path,
) -> None:
    secret_outside = tmp_path / "secret.txt"
    secret_outside.write_text("outside-secret", encoding="utf-8")

    client, course_dir = _make_mounted_files_course(
        tmp_path, access_mode="public", unlock_all=True
    )
    has_escape_link = _try_symlink(course_dir / "s1" / "escape.csv", secret_outside)
    has_dotfile_link = _try_symlink(course_dir / "s1" / "dotlink.csv", course_dir / "s1" / ".env")

    with client:
        for bad_path in (
            "%2e%2e/secret.txt",
            "s1/%2e%2e/%2e%2e/secret.txt",
            "%252e%252e/secret.txt",
            "..%5csecret.txt",
            "s1/.env",
            ".git/config",
        ):
            resp = client.get(f"/c/rt-course/session/s1/notebook/lab/files/{bad_path}")
            assert resp.status_code == 403, f"Expected 403 for {bad_path!r}, got {resp.status_code}"

        if has_escape_link:
            assert (
                client.get("/c/rt-course/session/s1/notebook/lab/files/s1/escape.csv").status_code
                == 403
            )
        if has_dotfile_link:
            assert (
                client.get("/c/rt-course/session/s1/notebook/lab/files/s1/dotlink.csv").status_code
                == 403
            )

        missing = client.get("/c/rt-course/session/s1/notebook/lab/files/s1/data/missing.csv")
        assert missing.status_code == 404


def test_notebook_session_payload_resolves_runtime_urls_and_mounted_files_in_all_modes(
    tmp_path: Path,
) -> None:
    # 1. disabled mode: never emits cdn_url even if configured in polymd.yaml.
    disabled_dir = tmp_path / "disabled"
    disabled_client, _ = _make_mounted_files_course(
        disabled_dir, access_mode="public", unlock_all=True
    )
    # Re-create with cdn_url configured alongside mode="disabled".
    disabled_course = disabled_dir / "course"
    disabled_client2, _ = _make_runtime_app(
        disabled_dir,
        runtime_yaml=(
            '  python_runtime:\n'
            '    mode: "disabled"\n'
            '    cdn_url: "https://cdn.example.invalid/pyodide/v0.27.5/full"'
        ),
        access_mode="public",
        unlock_all=True,
        course_dir=disabled_course,
    )
    del disabled_client
    with disabled_client2:
        resp = disabled_client2.get("/c/rt-course/session/s1?tab=lab")
        assert resp.status_code == 200
        _assert_no_coop_coep(resp)
        assert "cdn.example.invalid" not in resp.text
        assert not re.search(r"https?://", resp.text)
        cfg = _extract_notebook_config(resp.text)
        assert cfg["mode"] == "disabled"
        assert cfg["runtimeBaseUrl"] is None
        assert cfg["workerUrl"] is None
        assert cfg["allowPypi"] is False
        assert cfg["files"] == [
            {
                "path": "s1/data/sample.csv",
                "url": "/c/rt-course/session/s1/notebook/lab/files/s1/data/sample.csv",
            },
            {
                "path": "s1/data/missing.csv",
                "url": "/c/rt-course/session/s1/notebook/lab/files/s1/data/missing.csv",
            },
            {
                "path": "s1/escape.csv",
                "url": "/c/rt-course/session/s1/notebook/lab/files/s1/escape.csv",
            },
            {
                "path": "s1/dotlink.csv",
                "url": "/c/rt-course/session/s1/notebook/lab/files/s1/dotlink.csv",
            },
        ]

        sol_resp = disabled_client2.get("/c/rt-course/session/s1?tab=solution")
        assert sol_resp.status_code == 200
        _assert_no_coop_coep(sol_resp)
        sol_cfg = _extract_notebook_config(sol_resp.text)
        assert sol_cfg["files"][0] == {
            "path": "s1/data/sample.csv",
            "url": "/c/rt-course/session/s1/notebook/solution/files/s1/data/sample.csv",
        }
        assert sol_cfg["runtimeBaseUrl"] is None
        assert sol_cfg["workerUrl"] is None

    # 2. local mode: points at /runtime/pyodide/ and /static/js/pyodide-worker.js, never leaks cdn_url.
    local_dir = tmp_path / "local"
    local_course = local_dir / "course"
    _make_mounted_files_course(local_dir, access_mode="public", unlock_all=True)
    pyodide_dir = local_dir / "pyodide"
    pyodide_dir.mkdir()
    local_client, _ = _make_runtime_app(
        local_dir,
        runtime_yaml=(
            f'  python_runtime:\n'
            f'    mode: "local"\n'
            f'    local_dir: "{pyodide_dir.as_posix()}"\n'
            f'    cdn_url: "https://cdn.example.invalid/pyodide/v0.27.5/full"'
        ),
        access_mode="public",
        unlock_all=True,
        course_dir=local_course,
    )
    with local_client:
        resp = local_client.get("/c/rt-course/session/s1?tab=lab")
        assert resp.status_code == 200
        _assert_no_coop_coep(resp)
        assert "cdn.example.invalid" not in resp.text
        cfg = _extract_notebook_config(resp.text)
        assert cfg["mode"] == "local"
        assert cfg["runtimeBaseUrl"] == "/runtime/pyodide/"
        assert cfg["workerUrl"] == "/static/js/pyodide-worker.js"
        assert cfg["allowPypi"] is False
        assert cfg["files"][0] == {
            "path": "s1/data/sample.csv",
            "url": "/c/rt-course/session/s1/notebook/lab/files/s1/data/sample.csv",
        }

        sol_resp = local_client.get("/c/rt-course/session/s1?tab=solution")
        assert sol_resp.status_code == 200
        sol_cfg = _extract_notebook_config(sol_resp.text)
        assert sol_cfg["runtimeBaseUrl"] == "/runtime/pyodide/"
        assert sol_cfg["workerUrl"] == "/static/js/pyodide-worker.js"
        assert sol_cfg["files"][0] == {
            "path": "s1/data/sample.csv",
            "url": "/c/rt-course/session/s1/notebook/solution/files/s1/data/sample.csv",
        }

    # 3. cdn mode: emits normalized pinned CDN URL with trailing slash and workerUrl.
    cdn_dir = tmp_path / "cdn"
    cdn_course = cdn_dir / "course"
    _make_mounted_files_course(cdn_dir, access_mode="public", unlock_all=True)
    cdn_client, _ = _make_runtime_app(
        cdn_dir,
        runtime_yaml=(
            '  python_runtime:\n'
            '    mode: "cdn"\n'
            '    cdn_url: "https://mirror.example.edu/pyodide/v0.27.5/full"\n'
            '    allow_pypi: true'
        ),
        access_mode="public",
        unlock_all=True,
        course_dir=cdn_course,
    )
    with cdn_client:
        resp = cdn_client.get("/c/rt-course/session/s1?tab=lab")
        assert resp.status_code == 200
        _assert_no_coop_coep(resp)
        cfg = _extract_notebook_config(resp.text)
        assert cfg["mode"] == "cdn"
        assert cfg["runtimeBaseUrl"] == "https://mirror.example.edu/pyodide/v0.27.5/full/"
        assert cfg["workerUrl"] == "/static/js/pyodide-worker.js"
        assert cfg["allowPypi"] is True
        assert cfg["files"][0] == {
            "path": "s1/data/sample.csv",
            "url": "/c/rt-course/session/s1/notebook/lab/files/s1/data/sample.csv",
        }
