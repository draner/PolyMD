# ADR-0008: Declarative Course Theming and Layout without Custom CSS or Templates

- **Status**: Accepted
- **Date**: 2026-12-30

## Context

In `v0.1.0`, `course.yaml` exposes only `theme.accent`, while templates fix a light palette, monogram badge, and single layout structure. Course authors want branded, comfortable reading environments (including dark mode, local logos, typography choices, and alternative session layouts). Allowing arbitrary CSS, JavaScript, or Jinja2 template overrides inside Git-backed **Course Sources** would compromise WCAG AA contrast, dark-mode consistency, security, and the offline-first guarantees of [ADR-0005](0005-typed-markdown-documents-and-frontmatter.md).

## Decision

All theming and layout customization stays **declarative, Pydantic-validated, and backward compatible under `schema_version: "1"`**:

1. **Course Theme (`theme:` in `course.yaml`)**: Extends `accent` with optional `accent_dark` (auto-lightened WCAG AA fallback when omitted), `mode` (`light | dark | auto`, with browser `localStorage` user override), local course-confined `logo` and `favicon` paths, and offline typography presets (`sans | serif | editorial`).
2. **Platform-level harmony (`platform.theme:` in `polymd.yaml`)**: An optional matching block (`accent`, `accent_dark`, `mode`, `logo`, `favicon`) keeps `/`, `/login`, and `/admin` visually aligned with hosted **Courses**.
3. **Course Layout (`layout:` in `course.yaml`)**: Exposes declarative presentation options—`sessions_view` (`timeline | grid | compact`), `show_toc`, `show_durations`, `default_tab` (`lesson | slides | lab | quiz | solution`), and `content_width` (`standard | wide`).
4. **No custom CSS, JS, or template overrides**: `theme.custom_css`, arbitrary scripts, and Jinja2 template overrides inside **Course Sources** are intentionally disallowed in `v0.2.0`.
5. **Automated accessibility checks**: `polymd validate` checks declared theme colors for WCAG AA contrast (`>= 4.5:1`) and reports violations as warnings (failing when `--strict` is set).

## Considered Options

- **Opt-in `theme.custom_css` inside courses**: Rejected in `v0.2.0` because arbitrary stylesheets can introduce external `@import` URLs (breaking offline-first), break dark mode or responsive layouts, and undermine contrast guarantees.
- **Course-level Jinja2 template overrides**: Rejected because it couples course repositories to internal template contracts and makes platform upgrades brittle.
- **Bumping `schema_version` to `"2"`**: Rejected because every new `theme` and `layout` key is optional with safe defaults, preserving full compatibility with `v0.1.0` manifests.

## Consequences

- **Positive**: Existing `course.yaml` files work unchanged; dark mode, accessibility, and offline rendering remain enforced centrally by the **Platform**; authors get expressive visual variety without maintaining CSS.
- **Negative**: Highly bespoke visual designs that cannot be expressed through the declared tokens are out of scope until a concrete need justifies revisiting this decision.
