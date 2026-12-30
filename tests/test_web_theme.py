"""End-to-end HTTP tests for Polytechnique Studio theming, branding routes, and 2-tier header."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from polymd.config import (
    RuntimeSettings,
    load_platform_config,
)
from polymd.web import create_app


def _write_yaml(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _test_settings() -> RuntimeSettings:
    return RuntimeSettings(
        env="development",
        auth_secret_key="test-secret-key-for-theme-tests-32-chars",
        polymd_admin_key="super-secret-admin",
    )


def _write_minimal_course(course_dir: Path, extra_manifest: str = "") -> Path:
    course_dir.mkdir(parents=True, exist_ok=True)
    _write_yaml(
        course_dir / "course.yaml",
        f"""schema_version: "1"
title: "Applied Systems"
code: "SYS-201"
language: "fr"
{extra_manifest}
sessions:
  - id: "s1"
    title: "Foundations"
    lesson: "lessons/01.md"
""",
    )
    lesson = course_dir / "lessons" / "01.md"
    lesson.parent.mkdir(parents=True, exist_ok=True)
    lesson.write_text("# Intro\n\nHello `world`.\n", encoding="utf-8")
    return course_dir


def test_platform_branding_routes_serve_assets_and_enforce_confinement(
    tmp_path: Path,
) -> None:
    platform_dir = tmp_path / "platform"
    assets_dir = platform_dir / "assets"
    assets_dir.mkdir(parents=True)
    svg_logo = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"></svg>'
    (assets_dir / "logo.svg").write_text(svg_logo, encoding="utf-8")
    ico_bytes = b"\x00\x00\x01\x00\x01\x00"
    (assets_dir / "favicon.ico").write_bytes(ico_bytes)

    config_file = _write_yaml(
        platform_dir / "polymd.yaml",
        f"""platform:
  title: "Studio Portal"
  data_dir: "{(tmp_path / 'data').as_posix()}"
  theme:
    accent: "#1e3a8a"
    logo: "assets/logo.svg"
    favicon: "assets/favicon.ico"
courses: []
""",
    )
    config = load_platform_config(config_file)
    app = create_app(config, _test_settings(), run_startup_sync=False)
    with TestClient(app) as client:
        logo_resp = client.get("/platform/theme/logo")
        assert logo_resp.status_code == 200
        assert logo_resp.headers["content-type"].startswith("image/svg+xml")
        assert logo_resp.text == svg_logo

        fav_resp = client.get("/platform/theme/favicon")
        assert fav_resp.status_code == 200
        assert "icon" in fav_resp.headers["content-type"]
        assert fav_resp.content == ico_bytes


def test_platform_branding_routes_return_404_when_unset_or_missing(
    tmp_path: Path,
) -> None:
    platform_dir = tmp_path / "platform"
    config_file = _write_yaml(
        platform_dir / "polymd.yaml",
        f"""platform:
  title: "No Brand"
  data_dir: "{(tmp_path / 'data').as_posix()}"
courses: []
""",
    )
    app = create_app(
        load_platform_config(config_file),
        _test_settings(),
        run_startup_sync=False,
    )
    with TestClient(app) as client:
        assert client.get("/platform/theme/logo").status_code == 404
        assert client.get("/platform/theme/favicon").status_code == 404

    missing_cfg = _write_yaml(
        platform_dir / "missing.yaml",
        f"""platform:
  title: "Missing Brand"
  data_dir: "{(tmp_path / 'data2').as_posix()}"
  theme:
    logo: "assets/does-not-exist.svg"
    favicon: "assets/missing.ico"
courses: []
""",
    )
    app_missing = create_app(
        load_platform_config(missing_cfg),
        _test_settings(),
        run_startup_sync=False,
    )
    with TestClient(app_missing) as client:
        assert client.get("/platform/theme/logo").status_code == 404
        assert client.get("/platform/theme/favicon").status_code == 404


def test_platform_branding_routes_reject_dotfiles_and_escaping_symlinks(
    tmp_path: Path,
) -> None:
    platform_dir = tmp_path / "platform"
    platform_dir.mkdir(parents=True)
    secret_file = platform_dir / ".secret.svg"
    secret_file.write_text("<svg/>", encoding="utf-8")

    config_file = _write_yaml(
        platform_dir / "polymd.yaml",
        f"""platform:
  title: "Dotfile Brand"
  data_dir: "{(tmp_path / 'data').as_posix()}"
  theme:
    logo: ".secret.svg"
    favicon: "sub/.hidden.ico"
courses: []
""",
    )
    app = create_app(
        load_platform_config(config_file),
        _test_settings(),
        run_startup_sync=False,
    )
    with TestClient(app) as client:
        assert client.get("/platform/theme/logo").status_code == 403
        assert client.get("/platform/theme/favicon").status_code == 403

    outside = tmp_path / "outside.svg"
    outside.write_text("<svg>secret</svg>", encoding="utf-8")
    link_path = platform_dir / "link.svg"
    try:
        os.symlink(outside, link_path)
    except OSError:
        pytest.skip("OS does not permit creating symlinks without elevated privileges")

    config_sym = load_platform_config(
        _write_yaml(
            platform_dir / "safe.yaml",
            f"""platform:
  title: "Symlink Brand"
  data_dir: "{(tmp_path / 'data_sym').as_posix()}"
  theme:
    logo: "assets/ok.svg"
courses: []
""",
        )
    )
    # Bypass loader check to assert runtime route confinement as defense-in-depth.
    config_sym.platform.theme.logo = "link.svg"
    app_sym = create_app(config_sym, _test_settings(), run_startup_sync=False)
    with TestClient(app_sym) as client:
        assert client.get("/platform/theme/logo").status_code == 403


def test_course_branding_routes_enforce_access_mode_and_confinement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("THEME_COURSE_PASS", "student-secret")
    course_dir = _write_minimal_course(
        tmp_path / "course-a",
        """theme:
  accent: "#be123c"
  logo: "assets/logo.svg"
  favicon: "assets/fav.png"
""",
    )
    assets_dir = course_dir / "assets"
    assets_dir.mkdir(parents=True)
    svg_logo = '<svg xmlns="http://www.w3.org/2000/svg"><circle r="4"/></svg>'
    (assets_dir / "logo.svg").write_text(svg_logo, encoding="utf-8")
    png_bytes = b"\x89PNG\r\n\x1a\n"
    (assets_dir / "fav.png").write_bytes(png_bytes)

    no_brand_dir = _write_minimal_course(tmp_path / "course-b")
    bad_dir = _write_minimal_course(
        tmp_path / "course-c",
        """theme:
  logo: ".hidden.svg"
  favicon: "assets/missing.png"
""",
    )
    (bad_dir / ".hidden.svg").write_text("<svg/>", encoding="utf-8")

    config_file = _write_yaml(
        tmp_path / "polymd.yaml",
        f"""platform:
  title: "Studio Portal"
  data_dir: "{(tmp_path / 'data').as_posix()}"
courses:
  - slug: "course-a"
    source:
      type: "local"
      path: "{course_dir.as_posix()}"
    access:
      mode: "password"
      student_password_env: "THEME_COURSE_PASS"
  - slug: "course-b"
    source:
      type: "local"
      path: "{no_brand_dir.as_posix()}"
    access:
      mode: "public"
  - slug: "course-c"
    source:
      type: "local"
      path: "{bad_dir.as_posix()}"
    access:
      mode: "public"
""",
    )
    app = create_app(
        load_platform_config(config_file),
        _test_settings(),
        run_startup_sync=False,
    )
    with TestClient(app) as client:
        # Password-gated course redirects unauthenticated visitors.
        unauth_logo = client.get("/c/course-a/theme/logo", follow_redirects=False)
        assert unauth_logo.status_code == 303
        assert "/c/course-a/login" in unauth_logo.headers["location"]
        unauth_fav = client.get("/c/course-a/theme/favicon", follow_redirects=False)
        assert unauth_fav.status_code == 303

        # Authenticate as student and fetch branding assets.
        login = client.post(
            "/c/course-a/login",
            data={"password": "student-secret"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        logo = client.get("/c/course-a/theme/logo")
        assert logo.status_code == 200
        assert logo.headers["content-type"].startswith("image/svg+xml")
        assert logo.text == svg_logo
        fav = client.get("/c/course-a/theme/favicon")
        assert fav.status_code == 200
        assert fav.headers["content-type"].startswith("image/png")
        assert fav.content == png_bytes

        # Unset logo/favicon return 404.
        assert client.get("/c/course-b/theme/logo").status_code == 404
        assert client.get("/c/course-b/theme/favicon").status_code == 404

        # Dotfile returns 403; missing file returns 404.
        assert client.get("/c/course-c/theme/logo").status_code == 403
        assert client.get("/c/course-c/theme/favicon").status_code == 404


def test_course_branding_route_rejects_escaping_symlink(tmp_path: Path) -> None:
    course_dir = _write_minimal_course(
        tmp_path / "course-sym",
        """theme:
  logo: "assets/escape.svg"
""",
    )
    outside = tmp_path / "outside-secret.svg"
    outside.write_text("<svg>outside</svg>", encoding="utf-8")
    assets_dir = course_dir / "assets"
    assets_dir.mkdir(parents=True)
    try:
        os.symlink(outside, assets_dir / "escape.svg")
    except OSError:
        pytest.skip("OS does not permit creating symlinks without elevated privileges")

    config_file = _write_yaml(
        tmp_path / "polymd.yaml",
        f"""platform:
  title: "Studio Portal"
  data_dir: "{(tmp_path / 'data').as_posix()}"
courses:
  - slug: "course-sym"
    source:
      type: "local"
      path: "{course_dir.as_posix()}"
    access:
      mode: "public"
""",
    )
    app = create_app(
        load_platform_config(config_file),
        _test_settings(),
        run_startup_sync=False,
    )
    with TestClient(app) as client:
        assert client.get("/c/course-sym/theme/logo").status_code == 403


def test_platform_pages_render_platform_theme_and_no_flash_initializer(
    tmp_path: Path,
) -> None:
    platform_dir = tmp_path / "platform"
    assets_dir = platform_dir / "assets"
    assets_dir.mkdir(parents=True)
    (assets_dir / "p-logo.svg").write_text("<svg/>", encoding="utf-8")
    (assets_dir / "p-fav.svg").write_text("<svg/>", encoding="utf-8")

    config_file = _write_yaml(
        platform_dir / "polymd.yaml",
        f"""platform:
  title: "Studio Portal"
  default_language: "en"
  data_dir: "{(tmp_path / 'data').as_posix()}"
  theme:
    accent: "#1e3a8a"
    mode: "dark"
    logo: "assets/p-logo.svg"
    favicon: "assets/p-fav.svg"
courses: []
""",
    )
    app = create_app(
        load_platform_config(config_file),
        _test_settings(),
        run_startup_sync=False,
    )
    with TestClient(app) as client:
        for path in ("/", "/login"):
            resp = client.get(path)
            assert resp.status_code == 200
            html = resp.text
            assert 'data-theme-mode="dark"' in html
            assert 'data-font="editorial"' in html
            assert "--polymd-accent: #1e3a8a;" in html
            assert "--accent: #1e3a8a;" in html
            assert "--accent-dark:" in html
            assert 'src="/platform/theme/logo"' in html
            assert 'href="/platform/theme/favicon"' in html
            assert "data-theme-toggle" in html
            assert "/static/js/theme-init.js" in html
            assert "<script>" not in html
            assert "sas-topbar" in html
            assert "studio-subbar" not in html
            assert "http://" not in html and "https://" not in html

        # Extract the auto-lightened dark accent and verify WCAG AA contrast against #1c1b18.
        import re

        from polymd.config import contrast_ratio

        home_html = client.get("/").text
        match = re.search(r"--accent-dark:\s*(#[0-9a-fA-F]{6})", home_html)
        assert match is not None
        assert contrast_ratio(match.group(1), "#1c1b18") >= 4.5

        # Admin page also inherits platform theme.
        login = client.post(
            "/login",
            data={"password": "super-secret-admin"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        admin_html = client.get("/admin").text
        assert 'data-theme-mode="dark"' in admin_html
        assert "--polymd-accent: #1e3a8a;" in admin_html
        assert "sas-topbar-role" in admin_html
        assert "studio-subbar" not in admin_html
        assert "Super-Admin" in admin_html


def test_course_pages_apply_theme_font_switcher_and_drip_pill(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("C_TEACHER_PASS", "teach-secret")
    listed_dir = _write_minimal_course(
        tmp_path / "alpha",
        """theme:
  accent: "#be123c"
  accent_dark: "#fda4af"
  mode: "light"
  font: "serif"
  logo: "assets/alpha-logo.svg"
  favicon: "assets/alpha-fav.svg"
""",
    )
    (listed_dir / "assets").mkdir(parents=True)
    (listed_dir / "assets" / "alpha-logo.svg").write_text("<svg/>", encoding="utf-8")
    (listed_dir / "assets" / "alpha-fav.svg").write_text("<svg/>", encoding="utf-8")

    unlisted_dir = _write_minimal_course(
        tmp_path / "secret-course",
        """theme:
  accent: "#0f766e"
  font: "sans"
""",
    )

    config_file = _write_yaml(
        tmp_path / "polymd.yaml",
        f"""platform:
  title: "Studio Portal"
  default_language: "fr"
  data_dir: "{(tmp_path / 'data').as_posix()}"
courses:
  - slug: "alpha"
    listed: true
    source:
      type: "local"
      path: "{listed_dir.as_posix()}"
    access:
      mode: "public"
      teacher_password_env: "C_TEACHER_PASS"
  - slug: "secret-course"
    listed: false
    source:
      type: "local"
      path: "{unlisted_dir.as_posix()}"
    access:
      mode: "public"
""",
    )
    app = create_app(
        load_platform_config(config_file),
        _test_settings(),
        run_startup_sync=False,
    )
    with TestClient(app) as client:
        html = client.get("/c/alpha").text
        assert 'data-theme-mode="light"' in html
        assert 'data-font="serif"' in html
        assert "--polymd-accent: #be123c;" in html
        assert "--accent-dark: #fda4af;" in html
        assert 'src="/c/alpha/theme/logo"' in html
        assert 'href="/c/alpha/theme/favicon"' in html
        # Course switcher shows listed course alpha and does NOT leak unlisted secret-course.
        assert 'href="/c/alpha"' in html
        assert "SYS-201" in html
        assert "/c/secret-course" not in html
        # Single main navigation landmark preserved.
        assert html.count('aria-label="Navigation principale"') == 1
        # Swiss Academic Studio topbar without duplicated Drip progress pill in header.
        assert "sas-topbar" in html
        assert "studio-subbar" not in html
        assert "data-drip-progress-pill" not in html
        assert "data-course-sidebar" in html
        assert "1 / 1" in html

        # Visiting unlisted course directly applies its sans font & includes itself in switcher.
        unlisted_html = client.get("/c/secret-course").text
        assert 'data-font="sans"' in unlisted_html
        assert 'data-theme-mode="auto"' in unlisted_html
        assert "/c/secret-course" in unlisted_html
        assert "/c/alpha" in unlisted_html

        # Signing in as teacher shows role badge in .sas-topbar.
        login = client.post(
            "/c/alpha/login",
            data={"password": "teach-secret"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        teacher_html = client.get("/c/alpha").text
        assert "sas-topbar-role" in teacher_html
        assert "Enseignant" in teacher_html


def test_password_gated_login_page_hides_protected_course_branding_urls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LOCKED_PASS", "pw-123")
    locked_dir = _write_minimal_course(
        tmp_path / "locked",
        """theme:
  accent: "#0f766e"
  logo: "assets/logo.svg"
  favicon: "assets/fav.svg"
""",
    )
    config_file = _write_yaml(
        tmp_path / "polymd.yaml",
        f"""platform:
  title: "Studio Portal"
  data_dir: "{(tmp_path / 'data').as_posix()}"
courses:
  - slug: "locked"
    source:
      type: "local"
      path: "{locked_dir.as_posix()}"
    access:
      mode: "password"
      student_password_env: "LOCKED_PASS"
""",
    )
    app = create_app(
        load_platform_config(config_file),
        _test_settings(),
        run_startup_sync=False,
    )
    with TestClient(app) as client:
        login_html = client.get("/c/locked/login").text
        assert "/c/locked/theme/logo" not in login_html
        assert "/c/locked/theme/favicon" not in login_html
        assert "--polymd-accent: #0f766e;" in login_html


def test_static_css_and_js_contain_studio_tokens_and_zero_external_urls() -> None:
    css = Path("src/polymd/web/static/css/polymd.css").read_text(encoding="utf-8")
    js = Path("src/polymd/web/static/js/polymd.js").read_text(encoding="utf-8")
    init_js = Path("src/polymd/web/static/js/theme-init.js").read_text(encoding="utf-8")

    for token in (
        "--bg-page: #fbfaf8;",
        "--bg-card: #ffffff;",
        "--ink: #1c1917;",
        "--green: #2d5a3f;",
        "--ochre: #854d0e;",
        "--amber: #b45309;",
        "--crimson: #991b1b;",
        "--code-bg: #18181b;",
        '[data-theme="dark"]',
        "--bg-page: #141311;",
        "--bg-card: #1c1b18;",
        "--ink: #f5f3ef;",
        "--green: #6ee7b7;",
        "--ochre: #fcd34d;",
        "--crimson: #fda4af;",
        'data-font="editorial"',
        'data-font="serif"',
        'data-font="sans"',
        ".studio-top",
        ".studio-subbar",
        ".studio-course-pill",
        ".drip-pill",
        ".segmented-tabs",
        ".pill-tabs",
        ".split-5-7",
    ):
        assert token in css, f"Missing CSS token/rule: {token}"

    assert "http://" not in css and "https://" not in css
    assert "http://" not in js and "https://" not in js
    assert "http://" not in init_js and "https://" not in init_js
    assert "polymd-theme" in init_js
    assert "polymd-theme" in js
    assert "data-theme-toggle" in js


def test_legacy_css_primitives_use_theme_variables_and_icon_sizes_exist() -> None:
    import re

    css = Path("src/polymd/web/static/css/polymd.css").read_text(encoding="utf-8")

    # Missing Tailwind icon utility classes must be defined in polymd.css.
    assert re.search(r"\.w-3\s*\{[^}]*width:\s*0\.75rem", css)
    assert re.search(r"\.w-3\\\.5\s*\{[^}]*width:\s*0\.875rem", css)
    assert re.search(r"\.h-3\\\.5\s*\{[^}]*height:\s*0\.875rem", css)

    # No internal Forgejo ticket labels in public CSS section comments.
    assert "Ticket #" not in css

    # Extract every rule block for a selector and ensure no dark-mode-breaking hardcoded light colors.
    def blocks_for(selector: str) -> str:
        pattern = re.escape(selector) + r"\s*\{([^}]*)\}"
        return "\n".join(re.findall(pattern, css))

    input_rules = blocks_for(".polymd-input")
    assert "background-color: var(--bg-card)" in input_rules
    assert "#ffffff" not in input_rules.lower()

    btn_sec_rules = blocks_for(".polymd-btn-secondary")
    assert "background-color: var(--bg-card)" in btn_sec_rules
    assert "#ffffff" not in btn_sec_rules.lower()

    btn_pri_rules = blocks_for(".polymd-btn-primary")
    assert "#ffffff" not in btn_pri_rules.lower()
    assert "var(--polymd-accent-active)" in btn_pri_rules
    assert "var(--polymd-accent-ink-active)" in btn_pri_rules

    breadcrumb_rules = blocks_for(".polymd-breadcrumb-bar")
    assert "background-color: var(--bg-card)" in breadcrumb_rules
    assert "#ffffff" not in breadcrumb_rules.lower()

    table_head_rules = blocks_for(".polymd-table thead th") + "\n" + blocks_for(".polymd-table th")
    assert "var(--bg-page)" in table_head_rules
    assert "#f8fafc" not in table_head_rules.lower()

    # Studio-harmonized surfaces used by login.html and admin_platform.html.
    card_rules = blocks_for(".polymd-card")
    assert "var(--border)" in card_rules
    assert "#e2e8f0" not in card_rules.lower()

    alert_caution = blocks_for(".polymd-alert-caution")
    assert "#fef2f2" not in alert_caution.lower()
    assert "var(--crimson-bg-soft)" in alert_caution

    badge_muted = blocks_for(".polymd-badge-muted")
    assert "#f1f5f9" not in badge_muted.lower()
    assert "var(--bg-paper-2)" in badge_muted


def test_icon_tabs_and_controls_align_inline_without_wrapping() -> None:
    import re

    css = Path("src/polymd/web/static/css/polymd.css").read_text(encoding="utf-8")

    def blocks_for(selector: str) -> str:
        pattern = re.escape(selector) + r"\s*\{([^}]*)\}"
        return "\n".join(re.findall(pattern, css))

    for selector in (".pill-tab", ".seg-tab"):
        rules = blocks_for(selector)
        assert "display: inline-flex" in rules, f"{selector} must use display: inline-flex"
        assert "align-items: center" in rules, f"{selector} must vertically center icons"
        assert "white-space: nowrap" in rules, f"{selector} must keep icon and label on one line"
        assert "gap:" in rules, f"{selector} must define icon-to-label gap"

    for selector in (".polymd-btn", ".polymd-badge", ".polymd-tab", ".polymd-chip-link"):
        rules = blocks_for(selector)
        assert "white-space: nowrap" in rules, f"{selector} must keep content on one line"

    # Lucide SVGs inside inline-flex controls must not shrink when space is tight.
    assert re.search(r"\.pill-tab\s+svg[^{]*\{[^}]*flex-shrink:\s*0", css)
    assert re.search(r"\.seg-tab\s+svg[^{]*\{[^}]*flex-shrink:\s*0", css)
    assert re.search(r"\.btn\s+svg[^{]*\{[^}]*flex-shrink:\s*0", css)
    assert re.search(r"\.badge\s+svg[^{]*\{[^}]*flex-shrink:\s*0", css)


def test_code_block_wrapper_and_nested_pre_share_seamless_container() -> None:
    import re

    css = Path("src/polymd/web/static/css/polymd.css").read_text(encoding="utf-8")

    def blocks_for(selector: str) -> str:
        pattern = re.escape(selector) + r"\s*\{([^}]*)\}"
        return "\n".join(re.findall(pattern, css))

    wrapper = blocks_for(".polymd-code-block")
    assert "border: 1px solid var(--code-border)" in wrapper
    assert "background-color: var(--code-bg)" in wrapper
    assert "overflow: hidden" in wrapper
    assert "#334155" not in wrapper.lower()

    header = blocks_for(".polymd-code-header")
    assert "var(--code-header-bg)" in header
    assert "var(--code-ink)" in header
    assert "border-bottom: 1px solid var(--code-border)" in header
    assert "#1e293b" not in header.lower()

    copy_btn = blocks_for(".polymd-copy-btn")
    assert "var(--code-btn-bg)" in copy_btn
    assert "var(--code-btn-border)" in copy_btn
    assert "var(--code-btn-ink)" in copy_btn
    assert "#0f172a" not in copy_btn.lower()

    nested_pre_match = re.search(
        r"\.polymd-prose\s+\.polymd-code-block\s+pre[^{]*\{([^}]*)\}", css
    )
    assert nested_pre_match is not None, "Nested .polymd-code-block pre must override prose pre"
    nested_pre = nested_pre_match.group(1)
    assert "margin: 0" in nested_pre
    assert "border: 0" in nested_pre
    assert "border-radius: 0" in nested_pre

    highlight_match = re.search(r"\.polymd-code-block\s+\.highlight\s*\{([^}]*)\}", css)
    assert highlight_match is not None, "Nested Pygments .highlight wrapper must be reset"
    highlight_rules = highlight_match.group(1)
    assert "margin: 0" in highlight_rules
    assert "border-radius: 0" in highlight_rules


def test_dark_mode_tokens_cover_mermaid_prose_labs_quizzes_and_badges() -> None:
    import re

    css = Path("src/polymd/web/static/css/polymd.css").read_text(encoding="utf-8")

    def blocks_for(selector: str) -> str:
        pattern = re.escape(selector) + r"\s*\{([^}]*)\}"
        return "\n".join(re.findall(pattern, css))

    light_hex_pattern = re.compile(
        r"#(?:ffffff|f8fafc|f1f5f9|e2e8f0|cbd5e1|94a3b8|eff6ff|93c5fd|"
        r"ecfdf5|d1fae5|fef2f2|fee2e2|fef3c7|fffbeb|fde68a|fcd34d|"
        r"065f46|047857|92400e|b91c1c|991b1b|475569|1e293b|0f172a|334155|6ee7b7)",
        re.IGNORECASE,
    )

    selectors = (
        ".polymd-prose h2",
        ".polymd-mermaid",
        ".polymd-badge-accent",
        ".polymd-progress-track",
        ".polymd-chip",
        ".polymd-chip-open",
        ".polymd-chip-locked",
        ".polymd-tablist",
        ".polymd-tab:hover",
        ".polymd-tab-active",
        ".polymd-tab-lock-badge",
        ".polymd-doc-toolbar",
        ".polymd-session-pager",
        ".polymd-lab-section",
        ".polymd-lab-command-item",
        ".polymd-lab-command-meta",
        ".polymd-lab-command-pre",
        ".polymd-lab-download-item",
        ".polymd-quiz-header",
        ".polymd-quiz-section-heading",
        ".polymd-quiz-question",
        ".polymd-badge-bonus",
        ".polymd-quiz-option",
        ".polymd-quiz-option:hover",
        ".polymd-quiz-option:has(input:checked)",
        ".polymd-quiz-feedback",
        ".polymd-quiz-summary",
        ".polymd-quiz-review-item",
        ".polymd-quiz-review-correct",
        ".polymd-quiz-review-incorrect",
        ".polymd-quiz-review-correct .polymd-quiz-review-badge",
        ".polymd-quiz-review-incorrect .polymd-quiz-review-badge",
        ".polymd-section-title",
        ".polymd-collection-controls",
        ".polymd-select",
        ".polymd-collection-item",
        ".polymd-tag",
        ".polymd-criteria-item",
        ".polymd-criteria-bonus",
        ".polymd-check-item",
        ".polymd-score-bar",
        ".polymd-report-card-header",
        ".polymd-report-prose",
    )

    for selector in selectors:
        rules = blocks_for(selector)
        assert rules, f"Selector {selector} not found"
        match = light_hex_pattern.search(rules)
        assert match is None, f"{selector} retains hardcoded color {match.group(0)}"

    # Ensure dark-mode accent badge ink uses contrast-safe variable.
    assert "var(--polymd-accent-ink-active)" in blocks_for(".polymd-badge-accent")
    assert "var(--bg-card)" in blocks_for(".polymd-mermaid")
    assert "var(--border)" in blocks_for(".polymd-progress-track")


def test_course_logo_uses_course_title_as_alt_text(tmp_path: Path) -> None:
    course_dir = _write_minimal_course(
        tmp_path / "logo-course",
        """theme:
  accent: "#1e3a8a"
  logo: "assets/course-logo.svg"
""",
    )
    (course_dir / "assets").mkdir(parents=True)
    (course_dir / "assets" / "course-logo.svg").write_text("<svg/>", encoding="utf-8")

    config_file = _write_yaml(
        tmp_path / "polymd.yaml",
        f"""platform:
  title: "Platform Portal"
  default_language: "en"
  data_dir: "{(tmp_path / 'data').as_posix()}"
courses:
  - slug: "logo-course"
    source:
      type: "local"
      path: "{course_dir.as_posix()}"
    access:
      mode: "public"
""",
    )
    app = create_app(
        load_platform_config(config_file),
        _test_settings(),
        run_startup_sync=False,
    )
    with TestClient(app) as client:
        html = client.get("/c/logo-course").text
        assert 'src="/c/logo-course/theme/logo" alt="Applied Systems"' in html
        assert 'src="/c/logo-course/theme/logo" alt="Platform Portal"' not in html

