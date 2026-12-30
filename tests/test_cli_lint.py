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
