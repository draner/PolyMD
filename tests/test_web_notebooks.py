"""Integration tests for read-only Python Notebook rendering, assets, security, and downloads."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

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


def _make_notebook_course(
    tmp_path: Path,
    *,
    language: str = "en",
    access_mode: str = "public",
    unlock_all: bool = True,
) -> tuple[TestClient, dict[str, bytes]]:
    course_dir = tmp_path / "course"
    course_dir.mkdir(parents=True, exist_ok=True)

    # Session 1: plain standalone notebook lab + notebook solution
    s1_lab_bytes = _write_notebook(
        course_dir / "s1" / "lab.ipynb",
        [
            {
                "id": "c-md",
                "cell_type": "markdown",
                "metadata": {"editable": False, "deletable": False},
                "source": "# Plain Notebook\n\nWelcome to the lab.\n",
            },
            {
                "id": "c-code",
                "cell_type": "code",
                "execution_count": 1,
                "metadata": {"editable": True, "deletable": True},
                "source": 'msg = "</script><script>alert(99)</script>"\nprint(msg)',
                "outputs": [
                    {
                        "output_type": "display_data",
                        "data": {
                            "text/plain": ["ok"],
                            "text/html": ["<p><script>alert(1)</script>Safe HTML</p>"],
                            "image/svg+xml": [
                                '<svg viewBox="0 0 10 10" onload="alert(2)"><rect width="4" height="4"/></svg>'
                            ],
                        },
                    }
                ],
            },
        ],
    )
    s1_sol_bytes = _write_notebook(
        course_dir / "s1" / "solution.ipynb",
        [
            {
                "id": "sol-md",
                "cell_type": "markdown",
                "metadata": {},
                "source": "# Solution Notebook\n\nReference implementation.\n",
            },
            {
                "id": "sol-code",
                "cell_type": "code",
                "execution_count": 1,
                "metadata": {},
                "source": "answer = 42\nanswer",
                "outputs": [
                    {
                        "output_type": "execute_result",
                        "execution_count": 1,
                        "data": {"text/plain": ["42"]},
                    }
                ],
            },
        ],
    )

    # Session 2: extended object lab with instructions + starter kit + Mermaid + KaTeX + local image
    img_dir = course_dir / "s2" / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    (img_dir / "diagram.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (course_dir / "s2" / "starter.py").write_text("print('starter')\n", encoding="utf-8")
    (course_dir / "s2" / "instructions.md").write_text(
        """---
title: "Notebook Instructions"
downloads:
  - label: "Starter Script"
    path: "s2/starter.py"
---

## Overview

Read these instructions before running the notebook.
""",
        encoding="utf-8",
    )
    _write_notebook(
        course_dir / "s2" / "lab.ipynb",
        [
            {
                "id": "rich-md",
                "cell_type": "markdown",
                "metadata": {},
                "source": (
                    "## Rich Assets\n\n"
                    "Equation: $a^2 + b^2 = c^2$\n\n"
                    "![diagram](images/diagram.png)\n\n"
                    "```mermaid\nflowchart LR\n  A --> B\n```\n"
                ),
            }
        ],
    )

    # Session 3: classic Markdown lab & solution
    (course_dir / "s3").mkdir(parents=True, exist_ok=True)
    (course_dir / "s3" / "lab.md").write_text(
        "---\ntitle: Classic Lab\n---\n\nClassic markdown lab.\n", encoding="utf-8"
    )
    (course_dir / "s3" / "solution.md").write_text(
        "---\ntitle: Classic Solution\n---\n\nClassic markdown solution.\n", encoding="utf-8"
    )

    (course_dir / "course.yaml").write_text(
        f"""schema_version: "1"
title: "Notebook Course"
code: "NB-101"
language: "{language}"
defaults:
  first_session_open: true
  unlock_all: {"true" if unlock_all else "false"}
notebooks:
  packages:
    - "numpy"
    - "pandas>=2.0"
sessions:
  - id: "s1"
    title: "Plain Notebook Session"
    lab: "s1/lab.ipynb"
    solution: "s1/solution.ipynb"
  - id: "s2"
    title: "Rich Notebook Session"
    lab:
      notebook: "s2/lab.ipynb"
      instructions: "s2/instructions.md"
      packages:
        - "matplotlib"
        - "pandas>=2.0"
      files:
        - "s2/starter.py"
  - id: "s3"
    title: "Classic Session"
    lab: "s3/lab.md"
    solution: "s3/solution.md"
""",
        encoding="utf-8",
    )

    access_yaml = '      mode: "public"'
    if access_mode == "password":
        access_yaml = """      mode: "password"
      student_password_env: "NB_STUDENT_PW"
      teacher_password_env: "NB_TEACHER_PW" """

    cfg_path = tmp_path / "polymd.yaml"
    cfg_path.write_text(
        f"""platform:
  title: "PolyMD NB"
  default_language: "{language}"
  data_dir: "{(tmp_path / 'data').as_posix()}"
  sync_on_startup: false
  python_runtime:
    mode: "disabled"
courses:
  - slug: "nb-course"
    listed: true
    source:
      type: "local"
      path: "{course_dir.as_posix()}"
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
    client = TestClient(create_app(load_platform_config(cfg_path), settings, run_startup_sync=False))
    return client, {"s1_lab": s1_lab_bytes, "s1_sol": s1_sol_bytes}


def test_read_only_notebook_lab_and_solution_render_safely_in_disabled_mode(
    tmp_path: Path,
) -> None:
    client, _ = _make_notebook_course(tmp_path, language="en")
    with client:
        resp = client.get("/c/nb-course/session/s1?tab=lab")
        assert resp.status_code == 200
        html = resp.text

        assert "<script>" not in html
        assert 'class="sas-notebook"' in html
        assert "data-notebook-root" in html
        assert 'data-notebook-role="lab"' in html
        assert "sas-notebook-notice" in html
        assert "disabled" in html.lower()

        # Zero external CDN URLs on disabled mode.
        assert not re.search(r'(?:src|href)=["\']https?://', html, flags=re.IGNORECASE)
        # Plain notebook must not load Mermaid/KaTeX.
        assert "mermaid.min.js" not in html
        assert "katex.min.js" not in html
        assert "katex.min.css" not in html

        # XSS outputs must be sanitized in rendered HTML.
        assert "<script>alert(1)</script>" not in html
        assert "<script>alert(99)</script>" not in html
        assert 'onload="alert(2)"' not in html
        assert "Safe HTML" in html

        cfg = _extract_notebook_config(html)
        assert cfg["mode"] == "disabled"
        assert cfg["runtimeBaseUrl"] is None
        assert cfg["workerUrl"] is None
        assert cfg["allowPypi"] is False
        assert cfg["packages"] == ["numpy", "pandas>=2.0"]
        assert cfg["files"] == []
        assert cfg["courseSlug"] == "nb-course"
        assert cfg["sessionId"] == "s1"
        assert cfg["role"] == "lab"
        assert len(cfg["sourceSha256"]) == 64
        assert cfg["downloadOriginalUrl"] == "/c/nb-course/download/session/s1/lab/notebook"
        assert cfg["exportFilename"].endswith(".ipynb")
        assert len(cfg["cells"]) == 2
        assert cfg["cells"][0]["editable"] is False
        assert cfg["cells"][0]["deletable"] is False
        assert "<script>" not in json.dumps(cfg["cells"][1]["outputs"])
        assert isinstance(cfg["strings"], dict) and cfg["strings"]

        # Solution notebook uses crimson official-solution accent.
        sol_resp = client.get("/c/nb-course/session/s1?tab=solution")
        assert sol_resp.status_code == 200
        sol_html = sol_resp.text
        assert "sas-notebook--solution" in sol_html
        assert 'data-notebook-role="solution"' in sol_html
        assert "sas-badge-danger" in sol_html
        sol_cfg = _extract_notebook_config(sol_html)
        assert sol_cfg["role"] == "solution"
        assert sol_cfg["downloadOriginalUrl"] == "/c/nb-course/download/session/s1/solution"


def test_extended_notebook_lab_renders_instructions_starter_kit_packages_and_rich_assets(
    tmp_path: Path,
) -> None:
    client, _ = _make_notebook_course(tmp_path, language="fr")
    with client:
        resp = client.get("/c/nb-course/session/s2?tab=lab")
        assert resp.status_code == 200
        html = resp.text

        assert "Read these instructions before running the notebook." in html
        assert "sas-lab-starter" in html
        assert "Starter Script" in html
        assert "mermaid.min.js" in html
        assert "katex.min.js" in html
        assert "katex.min.css" in html
        assert '/c/nb-course/assets/s2/images/diagram.png' in html

        cfg = _extract_notebook_config(html)
        assert cfg["packages"] == ["numpy", "pandas>=2.0", "matplotlib"]

        # French disabled notice present.
        assert "désactivée" in html.lower() or "lecture seule" in html.lower()

        # Starter kit download still works for extended object labs.
        dl = client.get("/c/nb-course/download/session/s2/lab/0")
        assert dl.status_code == 200
        assert b"print('starter')" in dl.content


def test_notebook_downloads_enforce_access_mode_and_drip_content(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setenv("NB_STUDENT_PW", "stud-pw")
    monkeypatch.setenv("NB_TEACHER_PW", "teach-pw")
    client, raw_files = _make_notebook_course(
        tmp_path, access_mode="password", unlock_all=False
    )
    with client:
        # Unauthenticated redirects to login.
        unauth_lab = client.get(
            "/c/nb-course/download/session/s1/lab/notebook", follow_redirects=False
        )
        assert unauth_lab.status_code == 303
        assert "/c/nb-course/login" in unauth_lab.headers["location"]

        unauth_sol = client.get(
            "/c/nb-course/download/session/s1/solution", follow_redirects=False
        )
        assert unauth_sol.status_code == 303

        # Log in as student (s1 unlocked, s2 locked? wait: first_session_open opens s1 all? Let's check!)
        login_stud = client.post(
            "/c/nb-course/login", data={"password": "stud-pw"}, follow_redirects=False
        )
        assert login_stud.status_code == 303

        # s1 lab & solution open for student when first_session_open=true? Actually solution stays locked.
        ok_lab = client.get("/c/nb-course/download/session/s1/lab/notebook")
        assert ok_lab.status_code == 200
        assert ok_lab.headers["content-type"].startswith("application/x-ipynb+json")
        assert 'filename="nb-course-s1-lab.ipynb"' in ok_lab.headers["content-disposition"]
        assert ok_lab.content == raw_files["s1_lab"]

        # s1 solution is drip-locked for student by default.
        locked_sol = client.get("/c/nb-course/download/session/s1/solution")
        assert locked_sol.status_code == 403

        # s2 lab is drip-locked for student.
        locked_s2 = client.get("/c/nb-course/download/session/s2/lab/notebook")
        assert locked_s2.status_code == 403

        # Classic Markdown lab returns 404 on /lab/notebook.
        client.post(
            "/c/nb-course/login", data={"password": "teach-pw"}, follow_redirects=False
        )
        not_nb = client.get("/c/nb-course/download/session/s3/lab/notebook")
        assert not_nb.status_code == 404

        # Teacher bypasses Drip and can download solution .ipynb.
        ok_sol = client.get("/c/nb-course/download/session/s1/solution")
        assert ok_sol.status_code == 200
        assert ok_sol.headers["content-type"].startswith("application/x-ipynb+json")
        assert 'filename="nb-course-s1-solution.ipynb"' in ok_sol.headers["content-disposition"]
        assert ok_sol.content == raw_files["s1_sol"]

        # Classic Markdown solution still downloads as text/markdown.
        md_sol = client.get("/c/nb-course/download/session/s3/solution")
        assert md_sol.status_code == 200
        assert md_sol.headers["content-type"].startswith("text/markdown")
