"""End-to-end CLI tests for the v0.2.0 ``polymd validate`` authoring linter."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from polymd.cli import app
from polymd.markdown import Diagnostic

runner = CliRunner()


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_minimal_valid_course(
    course_dir: Path,
    *,
    theme_yaml: str = 'theme:\n  accent: "#1e3a8a"\n',
) -> None:
    _write(
        course_dir / "course.yaml",
        f"""schema_version: "1"
title: "Linter Test Course"
language: "en"
{theme_yaml}sessions:
  - id: "s1"
    title: "Session One"
    lesson: "lessons/s1.md"
""",
    )
    _write(course_dir / "lessons/s1.md", "---\ntitle: L1\n---\n# Lesson\n")


def test_diagnostic_supports_optional_hint_default_none() -> None:
    legacy = Diagnostic(severity="warning", code="sample", message="msg")
    assert legacy.hint is None

    with_hint = Diagnostic(
        severity="error",
        code="broken_link",
        message="Missing target",
        path="lessons/s1.md",
        line=5,
        hint="Create lessons/missing.md.",
    )
    assert with_hint.hint == "Create lessons/missing.md."


def test_validate_format_json_outputs_structured_summary_and_diagnostics(
    tmp_path: Path,
) -> None:
    course_dir = tmp_path / "valid-json"
    _build_minimal_valid_course(course_dir)

    result = runner.invoke(app, ["validate", "--format", "json", str(course_dir)])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload == {
        "valid": True,
        "mode": "course",
        "target": str(course_dir),
        "errors": 0,
        "warnings": 0,
        "diagnostics": [],
    }


def test_validate_format_json_strict_failure_and_invalid_format(tmp_path: Path) -> None:
    course_dir = tmp_path / "warn-json"
    _build_minimal_valid_course(course_dir)
    _write(
        course_dir / "course.yaml",
        """schema_version: "1"
title: "Warn Course"
language: "en"
sessions:
  - id: "s1"
    title: "S1"
    slides:
      source: "slides/s1.md"
""",
    )
    _write(course_dir / "slides/s1.md", "---\nmarp: true\n---\n# Slide\n")

    strict_res = runner.invoke(
        app, ["validate", "--strict", "--format", "json", str(course_dir)]
    )
    assert strict_res.exit_code == 1
    payload = json.loads(strict_res.stdout)
    assert payload["valid"] is False
    assert payload["mode"] == "course"
    assert payload["errors"] == 0
    assert payload["warnings"] == 1
    assert len(payload["diagnostics"]) == 1
    diag = payload["diagnostics"][0]
    assert set(diag.keys()) == {"severity", "code", "path", "line", "message", "hint"}
    assert diag["severity"] == "warning"
    assert diag["code"] == "uncompiled_slides"

    bad_fmt = runner.invoke(app, ["validate", "--format", "xml", str(course_dir)])
    assert bad_fmt.exit_code == 1
    assert "xml" in bad_fmt.output


def test_validate_links_skips_code_external_anchors_and_accepts_valid_relative_targets(
    tmp_path: Path,
) -> None:
    course_dir = tmp_path / "good-links"
    _build_minimal_valid_course(course_dir)
    _write(course_dir / "assets/diagram.svg", "<svg></svg>\n")
    _write(course_dir / "assets/my doc.md", "# Spaced\n")
    _write(course_dir / "docs/ref.md", "# Ref\n")
    _write(
        course_dir / "lessons/s1.md",
        """---
title: Links Showcase
---
# Links

Valid [ref](../docs/ref.md#section-1?v=2) and ![diagram](../assets/diagram.svg "Title").
Valid [spaced](<../assets/my doc.md>) and [encoded](../assets/my%20doc.md).
Valid [dir link](../docs/).
Nested [![badge](../assets/diagram.svg)](../docs/ref.md).
External [web](https://example.org), [http](http://example.org), [mail](mailto:hi@example.org), [tel](tel:+33102030405), [data](data:text/plain;base64,YQ==).
Anchor [here](#links) and query [q](?tab=notes).
Inline `[fake](missing.md)` and `![fake](missing.png)` must be skipped.

```markdown
[fenced](does-not-exist.md)
![fenced-img](nope.png)
```

~~~md
[tilde-fenced](also-missing.md)
~~~
""",
    )

    result = runner.invoke(
        app, ["validate", "--strict", "--format", "json", str(course_dir)]
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["valid"] is True
    assert payload["errors"] == 0
    assert payload["warnings"] == 0


def test_validate_reports_broken_links_and_images_with_exact_lines_and_hints(
    tmp_path: Path,
) -> None:
    course_dir = tmp_path / "broken-links"
    _build_minimal_valid_course(course_dir)
    (course_dir / "docs/sub").mkdir(parents=True)
    _write(
        course_dir / "lessons/s1.md",
        """---
title: Broken Links
---
Line 4 ok.
```md
[ignored](nope.md)
```
Line 8 has [missing](missing_page.md#intro).
Line 9 has ![missing img](../assets/missing.png).
Line 10 has ![dir not img](../docs/sub).
""",
    )

    result = runner.invoke(app, ["validate", "--format", "json", str(course_dir)])

    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["valid"] is False
    assert payload["errors"] == 3
    by_code_line = {(d["code"], d["line"]): d for d in payload["diagnostics"]}
    assert ("broken_link", 8) in by_code_line
    assert ("broken_image", 9) in by_code_line
    assert ("broken_image", 10) in by_code_line
    for diag in payload["diagnostics"]:
        assert diag["severity"] == "error"
        assert diag["path"] == "lessons/s1.md"
        assert diag["hint"]

    # Also verify text output prints Hint:
    text_res = runner.invoke(app, ["validate", str(course_dir)])
    assert text_res.exit_code == 1
    assert "lessons/s1.md:8" in text_res.output
    assert "Hint:" in text_res.output


def test_validate_flags_link_path_traversal_and_symlink_escape(
    tmp_path: Path,
) -> None:
    outside = tmp_path / "secret.md"
    outside.write_text("top secret\n", encoding="utf-8")

    course_dir = tmp_path / "traversal-links"
    _build_minimal_valid_course(course_dir)
    _write(
        course_dir / "lessons/s1.md",
        """---
title: Escape
---
[parent](../../secret.md)
[posix](/etc/passwd)
[win](C:\\secret.md)
""",
    )

    result = runner.invoke(app, ["validate", "--format", "json", str(course_dir)])
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["errors"] == 3
    assert [(d["code"], d["line"]) for d in payload["diagnostics"]] == [
        ("path_traversal", 4),
        ("path_traversal", 5),
        ("path_traversal", 6),
    ]
    assert all(d["hint"] for d in payload["diagnostics"])

    # Symlink escape inside course directory
    assets = course_dir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    evil_link = assets / "evil.md"
    try:
        evil_link.symlink_to(outside)
    except OSError:
        return  # Symlinks not permitted on this host
    _write(
        course_dir / "lessons/s1.md",
        "---\ntitle: Symlink\n---\n[sym](../assets/evil.md)\n",
    )
    sym_res = runner.invoke(app, ["validate", "--format", "json", str(course_dir)])
    assert sym_res.exit_code == 1
    sym_payload = json.loads(sym_res.stdout)
    assert sym_payload["diagnostics"][0]["code"] == "path_traversal"
    assert sym_payload["diagnostics"][0]["line"] == 4
    assert sym_payload["diagnostics"][0]["hint"]


def test_validate_does_not_warn_on_orphan_markdown_files(tmp_path: Path) -> None:
    course_dir = tmp_path / "orphan-course"
    _build_minimal_valid_course(course_dir)
    _write(course_dir / "notes/unreferenced.md", "# Draft\n\n[broken](missing.md)\n")

    result = runner.invoke(
        app, ["validate", "--strict", "--format", "json", str(course_dir)]
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["valid"] is True
    assert payload["errors"] == 0
    assert payload["warnings"] == 0
    assert payload["diagnostics"] == []


def test_validate_checks_collection_and_report_markdown_links(tmp_path: Path) -> None:
    course_dir = tmp_path / "col-rep-links"
    _write(
        course_dir / "course.yaml",
        """schema_version: "1"
title: "Collections & Reports"
language: "en"
resources:
  collections:
    - id: "refs"
      title: "Refs"
      dir: "data/refs"
assessments:
  reports:
    dir: "evaluations/2026"
""",
    )
    _write(
        course_dir / "data/refs/item.md",
        "---\nid: i1\ntitle: Item\ncategory: c\n---\nSee [bad](nope.md).\n",
    )
    _write(
        course_dir / "evaluations/2026/README.md",
        "---\ncohort: '2026'\nmax_score: 20\ncriteria:\n  - key: c1\n    label: C1\n    max: 20\n---\n# Cohort\n",
    )
    _write(
        course_dir / "evaluations/2026/report_a.md",
        "---\nid: t1\nname: Team A\nscores:\n  c1: 15\n---\n![bad](nope.png)\n",
    )

    result = runner.invoke(app, ["validate", "--format", "json", str(course_dir)])

    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    paths_codes = {(d["path"], d["code"]) for d in payload["diagnostics"]}
    assert ("data/refs/item.md", "broken_link") in paths_codes
    assert ("evaluations/2026/report_a.md", "broken_image") in paths_codes


def test_validate_checks_course_theme_logo_and_favicon_assets(tmp_path: Path) -> None:
    course_dir = tmp_path / "theme-assets"
    _build_minimal_valid_course(
        course_dir,
        theme_yaml=(
            'theme:\n'
            '  accent: "#1e3a8a"\n'
            '  logo: "assets/logo.svg"\n'
            '  favicon: "assets/favicon.svg"\n'
        ),
    )

    missing_res = runner.invoke(app, ["validate", "--format", "json", str(course_dir)])
    assert missing_res.exit_code == 1
    payload = json.loads(missing_res.stdout)
    assert payload["errors"] == 2
    assert {d["code"] for d in payload["diagnostics"]} == {"missing_theme_asset"}
    assert all(d["hint"] for d in payload["diagnostics"])

    _write(course_dir / "assets/logo.svg", "<svg></svg>\n")
    _write(course_dir / "assets/favicon.svg", "<svg></svg>\n")
    ok_res = runner.invoke(
        app, ["validate", "--strict", "--format", "json", str(course_dir)]
    )
    assert ok_res.exit_code == 0, ok_res.output


def test_validate_wcag_contrast_accepts_default_and_accessible_dark_accents(
    tmp_path: Path,
) -> None:
    for accent_dark in ("#60a5fa", "#93c5fd"):
        course_dir = tmp_path / f"wcag-ok-{accent_dark.lstrip('#')}"
        _build_minimal_valid_course(
            course_dir,
            theme_yaml=f'theme:\n  accent: "#1e3a8a"\n  accent_dark: "{accent_dark}"\n',
        )
        res = runner.invoke(
            app, ["validate", "--strict", "--format", "json", str(course_dir)]
        )
        assert res.exit_code == 0, res.output
        payload = json.loads(res.stdout)
        assert payload["warnings"] == 0
        assert payload["errors"] == 0


def test_validate_wcag_contrast_warns_and_fails_strict_on_low_contrast(
    tmp_path: Path,
) -> None:
    course_dir = tmp_path / "wcag-low"
    _build_minimal_valid_course(
        course_dir,
        theme_yaml='theme:\n  accent: "#facc15"\n  accent_dark: "#1e3a8a"\n',
    )

    normal = runner.invoke(app, ["validate", "--format", "json", str(course_dir)])
    assert normal.exit_code == 0, normal.output
    payload = json.loads(normal.stdout)
    assert payload["valid"] is True
    assert payload["errors"] == 0
    assert payload["warnings"] == 2
    by_code = {d["code"]: d for d in payload["diagnostics"]}
    assert "low_contrast_accent" in by_code
    assert "low_contrast_accent_dark" in by_code
    assert "1.53:1" in by_code["low_contrast_accent"]["message"]
    assert "white button ink" not in by_code["low_contrast_accent"]["message"].lower()
    assert "automatically" in by_code["low_contrast_accent"]["hint"].lower()
    assert by_code["low_contrast_accent"]["hint"]
    assert "1.66:1" in by_code["low_contrast_accent_dark"]["message"]
    assert by_code["low_contrast_accent_dark"]["hint"]
    assert "#facc15" in by_code["low_contrast_accent"]["message"]
    assert "#1e3a8a" in by_code["low_contrast_accent_dark"]["message"]

    strict = runner.invoke(
        app, ["validate", "--strict", "--format", "json", str(course_dir)]
    )
    assert strict.exit_code == 1
    assert json.loads(strict.stdout)["valid"] is False


def test_validate_platform_config_auto_detects_yaml_and_passes_when_complete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    local_course = tmp_path / "local-ok"
    _build_minimal_valid_course(local_course)
    _write(tmp_path / "brand/logo.svg", "<svg></svg>\n")
    cfg_path = tmp_path / "polymd.yaml"
    _write(
        cfg_path,
        """platform:
  title: "Portal"
  theme:
    accent: "#1e3a8a"
    accent_dark: "#60a5fa"
    logo: "brand/logo.svg"
courses:
  - slug: "remote-git"
    source:
      type: "git"
      url: "https://git.example.org/org/repo.git"
      token_env: "TEST_GIT_TOKEN_39"
    access:
      mode: "password"
      student_password_env: "TEST_STUDENT_PW_39"
      demo_password_env: "TEST_DEMO_PW_39"
      teacher_password_env: "TEST_TEACHER_PW_39"
    webhook_secret_env: "TEST_WEBHOOK_39"
  - slug: "local-ok"
    source:
      type: "local"
      path: "local-ok"
""",
    )
    for var in (
        "TEST_GIT_TOKEN_39",
        "TEST_STUDENT_PW_39",
        "TEST_DEMO_PW_39",
        "TEST_TEACHER_PW_39",
        "TEST_WEBHOOK_39",
    ):
        monkeypatch.setenv(var, f"super-secret-value-for-{var}")

    res = runner.invoke(app, ["validate", "--strict", "--format", "json", str(cfg_path)])

    assert res.exit_code == 0, res.output
    payload = json.loads(res.stdout)
    assert payload["valid"] is True
    assert payload["mode"] == "platform"
    assert payload["errors"] == 0
    assert payload["warnings"] == 0
    assert "super-secret-value" not in res.stdout


def test_validate_platform_warns_unset_env_vars_without_leaking_secrets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_val = "ULTRA_SECRET_DO_NOT_LEAK_XYZ_987"
    monkeypatch.setenv("TEST_SET_TEACHER_39", secret_val)
    for var in (
        "TEST_UNSET_STUDENT_39",
        "TEST_UNSET_DEMO_39",
        "TEST_UNSET_TOKEN_39",
        "TEST_UNSET_WEBHOOK_39",
        "TEST_UNSET_SSH_39",
    ):
        monkeypatch.delenv(var, raising=False)

    cfg_path = tmp_path / "custom.yml"
    _write(
        cfg_path,
        """platform:
  title: "Env Check"
  theme:
    accent: "#facc15"
    logo: "assets/missing-logo.svg"
courses:
  - slug: "token-course"
    source:
      type: "git"
      url: "https://git.example.org/org/a.git"
      token_env: "TEST_UNSET_TOKEN_39"
    access:
      mode: "password"
      student_password_env: "TEST_UNSET_STUDENT_39"
      demo_password_env: "TEST_UNSET_DEMO_39"
      teacher_password_env: "TEST_SET_TEACHER_39"
    webhook_secret_env: "TEST_UNSET_WEBHOOK_39"
  - slug: "ssh-course"
    source:
      type: "git"
      url: "git@git.example.org:org/b.git"
      ssh_key_env: "TEST_UNSET_SSH_39"
""",
    )

    res = runner.invoke(app, ["validate", "--format", "json", str(cfg_path)])

    assert res.exit_code == 1
    assert secret_val not in res.output
    payload = json.loads(res.stdout)
    assert payload["mode"] == "platform"
    codes = [d["code"] for d in payload["diagnostics"]]
    assert "low_contrast_accent" in codes
    assert "missing_theme_asset" in codes
    unset_msgs = [
        d["message"] for d in payload["diagnostics"] if d["code"] == "unset_env_var"
    ]
    assert len(unset_msgs) == 5
    joined = "\n".join(unset_msgs)
    for var in (
        "TEST_UNSET_STUDENT_39",
        "TEST_UNSET_DEMO_39",
        "TEST_UNSET_TOKEN_39",
        "TEST_UNSET_WEBHOOK_39",
        "TEST_UNSET_SSH_39",
    ):
        assert var in joined
    assert "TEST_SET_TEACHER_39" not in joined


def test_validate_platform_recursively_validates_local_courses(tmp_path: Path) -> None:
    broken_course = tmp_path / "broken-local"
    _build_minimal_valid_course(broken_course)
    _write(
        broken_course / "lessons/s1.md",
        "---\ntitle: L1\n---\nSee [missing](nope.md).\n",
    )

    bad_manifest = tmp_path / "bad-manifest"
    _write(bad_manifest / "course.yaml", "schema_version: '99'\ntitle: ''\n")

    cfg_path = tmp_path / "polymd.yaml"
    _write(
        cfg_path,
        """platform:
  title: "Multi Local"
courses:
  - slug: "broken-local"
    source:
      type: "local"
      path: "broken-local"
  - slug: "bad-manifest"
    source:
      type: "local"
      path: "bad-manifest"
  - slug: "missing-dir"
    source:
      type: "local"
      path: "does-not-exist"
""",
    )

    res = runner.invoke(app, ["validate", "--format", "json", str(cfg_path)])

    assert res.exit_code == 1
    payload = json.loads(res.stdout)
    assert payload["mode"] == "platform"
    pairs = {(d["path"], d["code"]) for d in payload["diagnostics"]}
    assert ("broken-local/lessons/s1.md", "broken_link") in pairs
    assert ("bad-manifest/course.yaml", "invalid_course_manifest") in pairs
    assert any(code == "missing_local_course" for _, code in pairs)


def test_validate_platform_and_course_override_flags(tmp_path: Path) -> None:
    course_dir = tmp_path / "my-course"
    _build_minimal_valid_course(course_dir)

    # Non-.yaml filename forced as platform config
    cfg_path = tmp_path / "platform.conf"
    _write(cfg_path, "platform:\n  title: Forced\ncourses: []\n")

    plat_res = runner.invoke(
        app, ["validate", "--platform", "--format", "json", str(cfg_path)]
    )
    assert plat_res.exit_code == 0, plat_res.output
    assert json.loads(plat_res.stdout)["mode"] == "platform"

    course_res = runner.invoke(
        app, ["validate", "--course", "--format", "json", str(course_dir)]
    )
    assert course_res.exit_code == 0, course_res.output
    assert json.loads(course_res.stdout)["mode"] == "course"

    both_res = runner.invoke(
        app, ["validate", "--platform", "--course", str(course_dir)]
    )
    assert both_res.exit_code == 1
    assert "--platform" in both_res.output and "--course" in both_res.output

    missing_yaml = runner.invoke(
        app, ["validate", "--format", "json", str(tmp_path / "absent.yaml")]
    )
    assert missing_yaml.exit_code == 1
    missing_payload = json.loads(missing_yaml.stdout)
    assert missing_payload["mode"] == "platform"
    assert missing_payload["valid"] is False
    assert missing_payload["diagnostics"][0]["code"] == "missing_platform_config"


def _write_valid_notebook(path: Path, *, title: str = "Notebook", extra_text: str = "") -> None:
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
        "cells": [
            {
                "id": "md-1",
                "cell_type": "markdown",
                "metadata": {},
                "source": f"# {title}\n\n{extra_text}\n",
            },
            {
                "id": "code-1",
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "source": "x = 1\n",
                "outputs": [],
            },
        ],
    }
    _write(path, json.dumps(payload, indent=2))


def test_validate_accepts_valid_notebook_lab_extended_and_solution(tmp_path: Path) -> None:
    course_dir = tmp_path / "nb-valid"
    _write(
        course_dir / "course.yaml",
        """schema_version: "1"
title: "Notebooks Course"
language: "en"
notebooks:
  packages:
    - "numpy>=1.26"
sessions:
  - id: "s1"
    title: "Standalone"
    lab: "labs/s1.ipynb"
    solution: "solutions/s1.ipynb"
  - id: "s2"
    title: "Extended"
    lab:
      notebook: "labs/s2.ipynb"
      instructions: "labs/s2_instructions.md"
      packages:
        - "matplotlib"
      files:
        - "labs/data/sample.csv"
""",
    )
    _write_valid_notebook(course_dir / "labs/s1.ipynb", title="Lab 1")
    _write_valid_notebook(course_dir / "solutions/s1.ipynb", title="Solution 1")
    _write_valid_notebook(course_dir / "labs/s2.ipynb", title="Lab 2")
    _write(course_dir / "labs/s2_instructions.md", "---\ntitle: Guide\n---\n# Guide\n")
    _write(course_dir / "labs/data/sample.csv", "a,b\n1,2\n")

    res = runner.invoke(app, ["validate", "--strict", "--format", "json", str(course_dir)])

    assert res.exit_code == 0, res.output
    payload = json.loads(res.stdout)
    assert payload["valid"] is True
    assert payload["errors"] == 0
    assert payload["warnings"] == 0


@pytest.mark.parametrize(
    "case_name,content,expected_substring",
    [
        ("malformed_json", "{not valid json", "json"),
        ("unsupported_nbformat", json.dumps({"nbformat": 3, "cells": []}), "nbformat"),
        ("cells_not_list", json.dumps({"nbformat": 4, "cells": {}}), "cells"),
        ("cell_not_object", json.dumps({"nbformat": 4, "cells": ["bad"]}), "object"),
        (
            "invalid_cell_type",
            json.dumps({"nbformat": 4, "cells": [{"cell_type": "widget", "source": ""}]}),
            "cell_type",
        ),
        (
            "invalid_cell_source",
            json.dumps({"nbformat": 4, "cells": [{"cell_type": "code", "source": 123}]}),
            "source",
        ),
    ],
)
def test_validate_reports_invalid_notebook_errors(
    tmp_path: Path,
    case_name: str,
    content: str,
    expected_substring: str,
) -> None:
    course_dir = tmp_path / f"nb-bad-{case_name}"
    _write(
        course_dir / "course.yaml",
        """schema_version: "1"
title: "Invalid Notebook"
language: "en"
sessions:
  - id: "s1"
    title: "S1"
    lab: "labs/s1.ipynb"
""",
    )
    _write(course_dir / "labs/s1.ipynb", content)

    json_res = runner.invoke(app, ["validate", "--format", "json", str(course_dir)])
    assert json_res.exit_code == 1
    payload = json.loads(json_res.stdout)
    assert payload["valid"] is False
    assert payload["errors"] == 1
    diag = payload["diagnostics"][0]
    assert diag["severity"] == "error"
    assert diag["code"] == "invalid_notebook"
    assert diag["path"] == "labs/s1.ipynb"
    assert expected_substring in diag["message"].lower()
    assert diag["hint"]

    text_res = runner.invoke(app, ["validate", str(course_dir)])
    assert text_res.exit_code == 1
    assert "invalid_notebook" in text_res.output
    assert "labs/s1.ipynb" in text_res.output
    assert "Hint:" in text_res.output


def test_validate_reports_invalid_solution_notebook_missing_files_and_bad_packages(
    tmp_path: Path,
) -> None:
    course_dir = tmp_path / "nb-missing-and-sol"
    _write(
        course_dir / "course.yaml",
        """schema_version: "1"
title: "Notebook Errors"
language: "en"
sessions:
  - id: "s1"
    title: "S1"
    lab:
      notebook: "labs/s1.ipynb"
      files:
        - "labs/data/missing.csv"
    solution: "solutions/missing.ipynb"
  - id: "s2"
    title: "S2"
    solution: "solutions/bad.ipynb"
""",
    )
    _write_valid_notebook(course_dir / "labs/s1.ipynb", title="Lab 1")
    _write(course_dir / "solutions/bad.ipynb", json.dumps({"nbformat": 2, "cells": []}))
    (course_dir / "labs/data_dir").mkdir(parents=True, exist_ok=True)
    _write(
        course_dir / "course.yaml",
        """schema_version: "1"
title: "Notebook Errors"
language: "en"
sessions:
  - id: "s1"
    title: "S1"
    lab:
      notebook: "labs/s1.ipynb"
      files:
        - "labs/data/missing.csv"
        - "labs/data_dir"
    solution: "solutions/missing.ipynb"
  - id: "s2"
    title: "S2"
    solution: "solutions/bad.ipynb"
""",
    )

    res = runner.invoke(app, ["validate", "--format", "json", str(course_dir)])
    assert res.exit_code == 1
    payload = json.loads(res.stdout)
    by_pair = {(d["path"], d["code"]) for d in payload["diagnostics"]}
    assert ("labs/data/missing.csv", "missing_notebook_file") in by_pair
    assert ("labs/data_dir", "missing_notebook_file") in by_pair
    assert ("solutions/missing.ipynb", "missing_file") in by_pair
    assert ("solutions/bad.ipynb", "invalid_notebook") in by_pair

    text_res = runner.invoke(app, ["validate", str(course_dir)])
    assert text_res.exit_code == 1
    assert "missing_notebook_file" in text_res.output
    assert "invalid_notebook" in text_res.output

    # Invalid packages[] syntax in course.yaml (course-level and session-level)
    for yaml_snippet in (
        'notebooks:\n  packages:\n    - "numpy; rm -rf /"\n',
        'sessions:\n  - id: "s1"\n    title: "S1"\n    lab:\n      notebook: "labs/s1.ipynb"\n      packages:\n        - "bad pkg!!"\n',
    ):
        bad_pkg_dir = tmp_path / f"bad-pkg-{hash(yaml_snippet) & 0xFFFF}"
        _write_valid_notebook(bad_pkg_dir / "labs/s1.ipynb")
        body = (
            'schema_version: "1"\ntitle: "Bad Pkg"\nlanguage: "en"\n'
            + (yaml_snippet + 'sessions: []\n' if yaml_snippet.startswith("notebooks:") else yaml_snippet)
        )
        _write(bad_pkg_dir / "course.yaml", body)
        pkg_res = runner.invoke(app, ["validate", "--format", "json", str(bad_pkg_dir)])
        assert pkg_res.exit_code == 1
        pkg_payload = json.loads(pkg_res.stdout)
        assert pkg_payload["diagnostics"][0]["code"] == "invalid_course_manifest"
        assert "package specifier" in pkg_payload["diagnostics"][0]["message"].lower()


def test_validate_warns_oversized_notebook_and_fails_strict(tmp_path: Path) -> None:
    from polymd.markdown import MAX_NOTEBOOK_BYTES

    course_dir = tmp_path / "nb-oversized"
    _write(
        course_dir / "course.yaml",
        """schema_version: "1"
title: "Oversized"
language: "en"
sessions:
  - id: "s1"
    title: "S1"
    lab: "labs/big.ipynb"
""",
    )
    _write_valid_notebook(
        course_dir / "labs/big.ipynb",
        title="Big Notebook",
        extra_text="A" * (MAX_NOTEBOOK_BYTES + 1024),
    )

    normal = runner.invoke(app, ["validate", "--format", "json", str(course_dir)])
    assert normal.exit_code == 0, normal.output
    payload = json.loads(normal.stdout)
    assert payload["valid"] is True
    assert payload["errors"] == 0
    assert payload["warnings"] == 1
    assert payload["diagnostics"][0]["code"] == "oversized_notebook"
    assert payload["diagnostics"][0]["path"] == "labs/big.ipynb"
    assert payload["diagnostics"][0]["hint"]

    strict = runner.invoke(app, ["validate", "--strict", "--format", "json", str(course_dir)])
    assert strict.exit_code == 1
    assert json.loads(strict.stdout)["valid"] is False

    text_res = runner.invoke(app, ["validate", str(course_dir)])
    assert text_res.exit_code == 0
    assert "oversized_notebook" in text_res.output
    assert "Hint:" in text_res.output


def test_validate_notebook_path_confinement_rejects_escape_and_symlink(
    tmp_path: Path,
) -> None:
    outside_nb = tmp_path / "outside.ipynb"
    _write_valid_notebook(outside_nb, title="Outside")
    outside_csv = tmp_path / "outside.csv"
    _write(outside_csv, "a\n1\n")

    # Manifest-level .. traversal rejected by schema
    trav_dir = tmp_path / "nb-traversal"
    _write(
        trav_dir / "course.yaml",
        """schema_version: "1"
title: "Traversal"
language: "en"
sessions:
  - id: "s1"
    title: "S1"
    lab: "../outside.ipynb"
""",
    )
    trav_res = runner.invoke(app, ["validate", "--format", "json", str(trav_dir)])
    assert trav_res.exit_code == 1
    assert json.loads(trav_res.stdout)["diagnostics"][0]["code"] == "invalid_course_manifest"

    # Symlink escapes on .ipynb and files[] caught by resolve_safe_path
    sym_dir = tmp_path / "nb-symlink"
    (sym_dir / "labs").mkdir(parents=True, exist_ok=True)
    _write(
        sym_dir / "course.yaml",
        """schema_version: "1"
title: "Symlink"
language: "en"
sessions:
  - id: "s1"
    title: "S1"
    lab:
      notebook: "labs/escape.ipynb"
      files:
        - "labs/escape.csv"
""",
    )
    try:
        (sym_dir / "labs/escape.ipynb").symlink_to(outside_nb)
        (sym_dir / "labs/escape.csv").symlink_to(outside_csv)
    except OSError:
        return  # Symlinks not permitted on this host

    sym_res = runner.invoke(app, ["validate", "--format", "json", str(sym_dir)])
    assert sym_res.exit_code == 1
    sym_payload = json.loads(sym_res.stdout)
    pairs = {(d["path"], d["code"]) for d in sym_payload["diagnostics"]}
    assert ("labs/escape.ipynb", "path_traversal") in pairs
    assert ("labs/escape.csv", "path_traversal") in pairs


def test_validate_platform_python_runtime_local_dir(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "pyodide-local"
    runtime_dir.mkdir(parents=True)
    not_a_dir = tmp_path / "pyodide.tar.bz2"
    _write(not_a_dir, "archive placeholder")

    # Valid existing directory
    ok_cfg = tmp_path / "ok.yaml"
    _write(
        ok_cfg,
        """platform:
  title: "Local Runtime OK"
  python_runtime:
    mode: "local"
    local_dir: "./pyodide-local"
courses: []
""",
    )
    ok_res = runner.invoke(app, ["validate", "--strict", "--format", "json", str(ok_cfg)])
    assert ok_res.exit_code == 0, ok_res.output
    assert json.loads(ok_res.stdout)["valid"] is True

    # Missing directory
    missing_cfg = tmp_path / "missing-rt.yaml"
    _write(
        missing_cfg,
        """platform:
  title: "Missing Runtime"
  python_runtime:
    mode: "local"
    local_dir: "./does-not-exist"
courses: []
""",
    )
    miss_json = runner.invoke(app, ["validate", "--format", "json", str(missing_cfg)])
    assert miss_json.exit_code == 1
    miss_payload = json.loads(miss_json.stdout)
    assert miss_payload["valid"] is False
    assert miss_payload["errors"] == 1
    diag = miss_payload["diagnostics"][0]
    assert diag["severity"] == "error"
    assert diag["code"] == "missing_python_runtime_dir"
    assert diag["path"] == "missing-rt.yaml"
    assert diag["hint"]

    miss_text = runner.invoke(app, ["validate", str(missing_cfg)])
    assert miss_text.exit_code == 1
    assert "missing_python_runtime_dir" in miss_text.output
    assert "Hint:" in miss_text.output

    # Path exists but is a file, not a directory
    file_cfg = tmp_path / "file-rt.yaml"
    _write(
        file_cfg,
        """platform:
  title: "File Runtime"
  python_runtime:
    mode: "local"
    local_dir: "./pyodide.tar.bz2"
courses: []
""",
    )
    file_res = runner.invoke(app, ["validate", "--format", "json", str(file_cfg)])
    assert file_res.exit_code == 1
    file_payload = json.loads(file_res.stdout)
    assert file_payload["diagnostics"][0]["code"] == "missing_python_runtime_dir"
    assert "not a directory" in file_payload["diagnostics"][0]["message"].lower()

    # disabled and cdn modes do not require local_dir
    for mode in ("disabled", "cdn"):
        other_cfg = tmp_path / f"{mode}.yaml"
        _write(
            other_cfg,
            f"""platform:
  title: "{mode}"
  python_runtime:
    mode: "{mode}"
courses: []
""",
        )
        other_res = runner.invoke(app, ["validate", "--strict", "--format", "json", str(other_cfg)])
        assert other_res.exit_code == 0, other_res.output
