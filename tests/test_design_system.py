"""Tests for the Swiss Academic Studio design system foundation (fonts, CSS layers, WCAG AA)."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from polymd.config import (
    CourseEntry,
    PlatformConfig,
    PolymdConfig,
    RuntimeSettings,
    contrast_ratio,
)
from polymd.web import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "src" / "polymd" / "web" / "static"
CSS_DIR = STATIC_DIR / "css"
FONTS_DIR = STATIC_DIR / "fonts"

LAYERED_CSS_FILES = (
    "fonts.css",
    "tokens.css",
    "base.css",
    "layout.css",
    "components.css",
    "prose.css",
    "admin.css",
)

EXPECTED_FONT_FILES = (
    "newsreader-latin-wght-normal.woff2",
    "newsreader-latin-wght-italic.woff2",
    "newsreader-latin-ext-wght-normal.woff2",
    "newsreader-latin-ext-wght-italic.woff2",
    "inter-latin-wght-normal.woff2",
    "inter-latin-wght-italic.woff2",
    "inter-latin-ext-wght-normal.woff2",
    "inter-latin-ext-wght-italic.woff2",
    "jetbrains-mono-latin-wght-normal.woff2",
    "jetbrains-mono-latin-wght-italic.woff2",
    "jetbrains-mono-latin-ext-wght-normal.woff2",
    "jetbrains-mono-latin-ext-wght-italic.woff2",
)


def _make_client(tmp_path: Path, courses: list[CourseEntry] | None = None) -> TestClient:
    config = PolymdConfig(
        platform=PlatformConfig(
            title="PolyMD Studio",
            subtitle="Swiss Academic Studio",
            default_language="en",
            data_dir=str(tmp_path / "data"),
            sync_on_startup=False,
        ),
        courses=courses or [],
    )
    settings = RuntimeSettings(
        env="development",
        admin_key="test-admin-key",
        auth_secret_key="0123456789abcdef0123456789abcdef",
        cookie_secure=False,
        database_url=f"sqlite:///{(tmp_path / 'data' / 'test.db').as_posix()}",
    )
    return TestClient(create_app(config, settings, run_startup_sync=False))


def _parse_css_vars(css: str, selector: str) -> dict[str, str]:
    """Extract custom properties defined directly inside the given selector block."""
    pattern = re.compile(re.escape(selector) + r"\s*\{([^}]*)\}", re.DOTALL)
    match = pattern.search(css)
    assert match is not None, f"Selector block '{selector}' not found in tokens.css"
    body = re.sub(r"/\*.*?\*/", "", match.group(1), flags=re.DOTALL)
    props: dict[str, str] = {}
    for line in body.splitlines():
        prop_match = re.match(r"^\s*(--[a-z0-9-]+)\s*:\s*([^;]+);", line)
        if prop_match:
            props[prop_match.group(1)] = prop_match.group(2).strip()
    return props


def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    cleaned = color.strip().lstrip("#")
    assert len(cleaned) == 6, f"Expected 6-digit hex color, got: {color!r}"
    return int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16)


def _composite_over(color: str, backdrop_hex: str) -> str:
    """Resolve hex or rgba() color composited over an opaque hex backdrop."""
    value = color.strip().lower()
    if value.startswith("#"):
        return value
    rgba_match = re.match(
        r"^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([0-9.]+)\s*)?\)$",
        value,
    )
    assert rgba_match is not None, f"Unsupported color syntax in token audit: {color!r}"
    r, g, b = int(rgba_match.group(1)), int(rgba_match.group(2)), int(rgba_match.group(3))
    alpha = float(rgba_match.group(4)) if rgba_match.group(4) is not None else 1.0
    br, bg, bb = _hex_to_rgb(backdrop_hex)
    cr = round(r * alpha + br * (1.0 - alpha))
    cg = round(g * alpha + bg * (1.0 - alpha))
    cb = round(b * alpha + bb * (1.0 - alpha))
    return f"#{cr:02x}{cg:02x}{cb:02x}"


def test_vendored_variable_woff2_fonts_and_licenses_are_valid(tmp_path: Path) -> None:
    for filename in EXPECTED_FONT_FILES:
        font_path = FONTS_DIR / filename
        assert font_path.is_file(), f"Missing vendored font file: {filename}"
        header = font_path.read_bytes()[:4]
        assert header == b"wOF2", f"Invalid WOFF2 magic header in {filename}: {header!r}"

    for license_name in ("OFL-newsreader.txt", "OFL-inter.txt", "OFL-jetbrains-mono.txt"):
        assert (FONTS_DIR / license_name).is_file(), f"Missing font license: {license_name}"

    fonts_css = (CSS_DIR / "fonts.css").read_text(encoding="utf-8")
    assert "http://" not in fonts_css and "https://" not in fonts_css
    assert "font-display: swap" in fonts_css
    for family in ('"Newsreader"', '"Inter"', '"JetBrains Mono"'):
        assert f"font-family: {family}" in fonts_css

    with _make_client(tmp_path) as client:
        resp = client.get("/static/css/fonts.css")
        assert resp.status_code == 200
        refs = re.findall(r"url\(([^)]+)\)", fonts_css)
        assert len(refs) == len(EXPECTED_FONT_FILES)
        for ref in refs:
            cleaned = ref.strip().strip("\"'")
            assert cleaned.startswith("../fonts/"), f"Unexpected font URL: {cleaned}"
            font_url = f"/static/fonts/{cleaned.removeprefix('../fonts/')}"
            font_resp = client.get(font_url)
            assert font_resp.status_code == 200, f"Font not served: {font_url}"
            assert font_resp.content[:4] == b"wOF2"


def test_layered_stylesheets_serve_cleanly_without_hardcoded_component_hexes(
    tmp_path: Path,
) -> None:
    with _make_client(tmp_path) as client:
        for css_name in LAYERED_CSS_FILES:
            css_path = CSS_DIR / css_name
            assert css_path.is_file(), f"Missing layered stylesheet: {css_name}"
            text = css_path.read_text(encoding="utf-8")
            assert "http://" not in text and "https://" not in text
            resp = client.get(f"/static/css/{css_name}")
            assert resp.status_code == 200, f"Stylesheet not served: {css_name}"

    tokens_css = (CSS_DIR / "tokens.css").read_text(encoding="utf-8")
    assert "@layer tokens, base, layout, components, prose, admin;" in tokens_css
    assert "@layer tokens" in tokens_css

    base_css = (CSS_DIR / "base.css").read_text(encoding="utf-8")
    assert "@layer base" in base_css
    assert "scroll-padding-top" in base_css
    assert "touch-action: manipulation" in base_css
    assert ":focus-visible" in base_css
    assert "prefers-reduced-motion" in base_css
    assert "tabular-nums" in base_css

    hex_re = re.compile(r"#[0-9a-fA-F]{3,8}\b")
    for css_name in ("base.css", "layout.css", "components.css", "prose.css", "admin.css"):
        raw = (CSS_DIR / css_name).read_text(encoding="utf-8")
        no_comments = re.sub(r"/\*.*?\*/", "", raw, flags=re.DOTALL)
        matches = hex_re.findall(no_comments)
        assert not matches, f"Hardcoded hex colors found in {css_name}: {matches}"


def test_tokens_css_light_and_dark_pairs_pass_wcag_aa() -> None:
    tokens_css = (CSS_DIR / "tokens.css").read_text(encoding="utf-8")
    light = _parse_css_vars(tokens_css, ":root")
    dark_overrides = _parse_css_vars(tokens_css, '[data-theme="dark"]')
    dark = {**light, **dark_overrides}

    pairs: list[tuple[str, str]] = [
        ("--ink", "--bg-page"),
        ("--ink", "--bg-card"),
        ("--ink", "--bg-subtle"),
        ("--ink", "--bg-paper-2"),
        ("--ink-body", "--bg-page"),
        ("--ink-body", "--bg-card"),
        ("--ink-body", "--bg-paper-2"),
        ("--ink-muted", "--bg-page"),
        ("--ink-muted", "--bg-card"),
        ("--ink-muted", "--bg-paper-2"),
        ("--ink-soft", "--bg-page"),
        ("--ink-soft", "--bg-card"),
        ("--ink-soft", "--bg-paper-2"),
        ("--ink-faint", "--bg-page"),
        ("--ink-faint", "--bg-card"),
        ("--ink-faint", "--bg-subtle"),
        ("--ink-faint", "--bg-paper-2"),
        ("--ink-faint", "--bg-hover"),
        ("--green", "--green-bg"),
        ("--green", "--bg-card"),
        ("--ochre", "--ochre-bg"),
        ("--ochre", "--bg-card"),
        ("--amber-text", "--amber-bg"),
        ("--amber-text", "--bg-card"),
        ("--info", "--info-bg"),
        ("--info", "--bg-card"),
        ("--crimson", "--crimson-bg"),
        ("--crimson", "--crimson-bg-soft"),
        ("--crimson", "--bg-card"),
        ("--crimson-2", "--crimson-bg-soft"),
        ("--crimson-2", "--bg-card"),
        ("--code-ink", "--code-bg"),
        ("--code-ink", "--code-header-bg"),
        ("--topbar-ink", "--topbar-bg"),
        ("--topbar-ink-muted", "--topbar-bg"),
    ]

    for mode_name, tokens in (("light", light), ("dark", dark)):
        card_bg = tokens["--bg-card"]
        for fg_key, bg_key in pairs:
            fg = tokens[fg_key]
            bg = _composite_over(tokens[bg_key], card_bg)
            ratio = contrast_ratio(fg, bg)
            assert ratio >= 4.5, (
                f"[{mode_name}] {fg_key} ({fg}) on {bg_key} ({bg}) failed WCAG AA: {ratio:.2f}:1"
            )

        # Also check accent foreground/background pairings.
        accent_key = "--accent" if mode_name == "light" else "--accent-dark"
        accent_ink_key = "--accent-ink" if mode_name == "light" else "--accent-dark-ink"
        assert contrast_ratio(tokens[accent_key], tokens["--bg-page"]) >= 4.5
        assert contrast_ratio(tokens[accent_key], tokens["--bg-card"]) >= 4.5
        assert contrast_ratio(tokens[accent_ink_key], tokens[accent_key]) >= 4.5
        # Focus ring contrast >= 3:1 (WCAG 2.2 AA).
        assert contrast_ratio(tokens[accent_key], tokens["--bg-page"]) >= 3.0


def _write_course_manifest(root: Path, *, title: str, code: str, mode: str = "public") -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "course.yaml").write_text(
        f"""schema_version: "1"
title: "{title}"
code: "{code}"
subtitle: "Subtitle for {code}"
description: "Description for {title}."
duration: "6h"
language: "en"
sessions:
  - id: "s1"
    title: "Intro"
""",
        encoding="utf-8",
    )


def _make_course_client(
    tmp_path: Path,
    count: int,
    *,
    monkeypatch_env: tuple[str, str] | None = None,
) -> TestClient:
    from polymd.config import load_platform_config

    courses_yaml: list[str] = []
    for idx in range(1, count + 1):
        cdir = tmp_path / f"c{idx}"
        _write_course_manifest(cdir, title=f"Course {idx}", code=f"CS-10{idx}")
        access_block = '      mode: "public"'
        if monkeypatch_env and idx == 1:
            access_block = f"""      mode: "password"
      student_password_env: "{monkeypatch_env[0]}" """
        courses_yaml.append(
            f"""  - slug: "course-{idx}"
    listed: true
    source:
      type: "local"
      path: "{cdir.as_posix()}"
    access:
{access_block}"""
        )

    cfg = tmp_path / "polymd.yaml"
    cfg.write_text(
        f"""platform:
  title: "Swiss Studio"
  subtitle: "Academic Platform"
  default_language: "en"
  data_dir: "{(tmp_path / 'data').as_posix()}"
  sync_on_startup: false
courses:
"""
        + "\n".join(courses_yaml)
        + "\n",
        encoding="utf-8",
    )
    settings = RuntimeSettings(
        env="development",
        admin_key="super-secret-admin",
        auth_secret_key="0123456789abcdef0123456789abcdef",
        cookie_secure=False,
        database_url=f"sqlite:///{(tmp_path / 'data' / 'test.db').as_posix()}",
    )
    return TestClient(create_app(load_platform_config(cfg), settings, run_startup_sync=False))


def _assert_migrated_shell(html: str) -> None:
    for css_name in LAYERED_CSS_FILES:
        assert f'/static/css/{css_name}"' in html, f"Missing layered stylesheet {css_name}"
    assert "/static/js/ui-feedback.js" in html
    assert "/static/js/topbar.js" in html
    assert "tailwind.min.css" not in html
    assert "polymd.css" not in html
    assert "alpine.min.js" not in html
    assert "mermaid.min.js" not in html
    assert "katex.min.js" not in html
    assert "katex.min.css" not in html
    assert "sas-topbar" in html
    assert "studio-subbar" not in html
    assert 'id="sas-toast-region"' in html
    assert 'aria-live="polite"' in html
    assert 'id="sas-alert-region"' in html
    assert "<script>" not in html


def test_catalog_filter_threshold_and_migrated_shell(tmp_path: Path) -> None:
    with _make_course_client(tmp_path / "three", 3) as client:
        html = client.get("/").text
        _assert_migrated_shell(html)
        assert "data-catalog-filter" not in html
        assert "sas-card-stretched-link" in html
        assert "data-course-switcher" in html
        assert "CS-101" in html
        assert "CS-103" in html

    with _make_course_client(tmp_path / "four", 4) as client:
        html = client.get("/").text
        _assert_migrated_shell(html)
        assert "data-catalog-filter" in html
        assert "data-catalog-count" in html
        assert "data-catalog-empty" in html
        assert "CS-104" in html


def test_login_and_error_pages_use_swiss_academic_studio_and_a11y_contracts(
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    import pytest

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    monkeypatch.setenv("C1_STUDENT_PASS", "stud-secret")
    with _make_course_client(tmp_path, 2, monkeypatch_env=("C1_STUDENT_PASS", "stud-secret")) as client:
        # Platform login GET
        login_html = client.get("/login").text
        _assert_migrated_shell(login_html)
        assert "data-password-toggle" in login_html
        assert 'aria-pressed="false"' in login_html
        assert "data-login-form" in login_html
        assert "data-busy-label=" in login_html
        assert "onpaste" not in login_html.lower()
        assert "aria-invalid" not in login_html

        # Platform login invalid POST -> role="alert" linked via aria-describedby
        bad = client.post("/login", data={"password": "wrong"})
        assert bad.status_code == 401
        bad_html = bad.text
        _assert_migrated_shell(bad_html)
        assert 'id="login-error-alert"' in bad_html
        assert 'role="alert"' in bad_html
        assert 'aria-describedby="login-error-alert"' in bad_html
        assert 'aria-invalid="true"' in bad_html

        # Course login GET
        course_login = client.get("/c/course-1/login").text
        _assert_migrated_shell(course_login)
        assert "Course 1" in course_login
        assert "data-password-toggle" in course_login

        # Error page (404)
        err = client.get("/does-not-exist-404")
        assert err.status_code == 404
        _assert_migrated_shell(err.text)
        assert "sas-error-card" in err.text
        assert "404" in err.text

