# ADR-0011: Swiss Academic Studio Design System & Expand-Phase Migration

- **Status**: Accepted (expand and contract phases complete)
- **Date**: 2026-12-30
- **Related**: [ADR-0008](0008-declarative-course-theming-and-layout.md), [ADR-0010](0010-slide-presenter-role-boundary-and-marp-bridge.md), [Design System Specification](../design-system.md)

## Context

PolyMD accumulated four overlapping CSS layers (`polymd.css` v0.1 primitives, partial Studio classes, Admin styles, and a truncated precompiled Tailwind subset) totaling more than 4,200 lines alongside an unused Alpine.js runtime and unconditional loading of KaTeX and Mermaid (2.67 MB) on every page. Declared font families (`Newsreader`, `Inter`, `JetBrains Mono`) had no local `@font-face` files, falling back to unpredictable system fonts. Several faint text tokens failed WCAG 2.1 AA contrast, and stacked headers consumed excessive vertical space before page content.

## Decision

1. **Pure layered CSS (zero build step)**: Introduce seven modular stylesheets under `src/polymd/web/static/css/` (`fonts.css`, `tokens.css`, `base.css`, `layout.css`, `components.css`, `prose.css`, `admin.css`) ordered via `@layer tokens, base, layout, components, prose, admin;`. Component, layout, prose, and admin layers reference semantic tokens exclusively (zero hardcoded hex colors).
2. **Offline vendored variable WOFF2 typography**: Vendor genuine OFL-1.1 Latin and Latin-ext variable WOFF2 files (normal + italic) for `Newsreader`, `Inter`, and `JetBrains Mono` directly in `src/polymd/web/static/fonts/` with license notices and `font-display: swap`.
3. **Incremental migration & contract completion**: During the expand phase, `render_template()` exposed `use_legacy_css: bool = True` so unmigrated views kept loading legacy unlayered assets while migrated views opted into `use_legacy_css=False`. Once every view migrated onto the Swiss Academic Studio shell, the contract phase removed `use_legacy_css`, `polymd.css`, `polymd.js`, `vendor/tailwind/`, `vendor/alpine/`, and the unused `partials/course_nav.html` partial.
4. **Conditional heavy runtime loading**: Add `detect_rich_assets(*html_fragments) -> tuple[bool, bool]` in `polymd.markdown.renderer` and `needs_mermaid` / `needs_katex` flags on `render_template()`. Emit KaTeX CSS/JS and Mermaid JS only on pages whose rendered content (including all items of dynamic Collection explorers) actually requires them.
5. **Single compact topbar & two-tier feedback**: Replace stacked bars on migrated views with a single sticky `56px` `.sas-topbar` (brand/logo, accessible Course switcher dropdown, breadcrumb slot, search slot, role badge, language pill, theme toggle, account action) paired with `window.PolyMDFeedback` (auto-dismissing polite bottom-right toasts + persistent dismissible `role="alert"` banners).
6. **Adaptive App Shell (collapsible Course sidebar & mobile drawer)**: On Course routes, pair the compact topbar with a persistent left navigation rail (`partials/course_sidebar.html`, `course-shell.js`) that collapses to icon-only mode on desktop (`localStorage["polymd-sidebar-collapsed"]`, defaulting to `course.yaml` `layout.sidebar_collapsed`) and converts into a focus-trapped slide-over drawer below `1024px`.
7. **Automated contrast enforcement**: Verify every light and dark text/surface semantic pair parsed directly from `tokens.css` passes WCAG 2.1 AA (`>= 4.5:1`) in pytest.

## Consequences

- **Positive**: Dramatically smaller payload on non-Markdown pages (no 2.67 MB Mermaid or unused Alpine.js); consistent real typography offline; guaranteed WCAG AA light/dark contrast; safe incremental migration keeping all unmigrated routes green; consistent single-click Course navigation across Overview, Sessions, Resources, Assessments, and Course Admin.
- **Trade-off**: Removing legacy unlayered utilities requires every view to use semantic `.sas-*` classes from the layered stylesheets; standalone presentation views (`slides_viewer.html`, `slides_presenter.html`) share `fonts.css` and `tokens.css` directly with `slide-presenter.css`. The adaptive Course sidebar trades ~`260px` of horizontal viewport width on desktop (mitigated by collapse persistence and `layout.sidebar_collapsed`) for persistent orientation and Drip visibility cues; mobile drawer state requires focus trapping, scroll locking, and Escape/backdrop dismissal.
