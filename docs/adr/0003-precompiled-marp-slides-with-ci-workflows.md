# ADR-0003: Precompiled Marp Slides with Bundled CI Workflows

- **Status**: Accepted
- **Date**: 2026-12-30

## Context

Compiling Marp Markdown decks into HTML and PDF at runtime inside a Docker container requires Node.js, `@marp-team/marp-cli`, and headless Chromium (~800 MB–1 GB image size and significant RAM pressure on modest Coolify servers).

## Decision

PolyMD adopts **precompiled Marp slide delivery**:

- The PolyMD runtime container stays **Python-only and lightweight**.
- If a session declares compiled `.html` and/or `.pdf` slide files in `course.yaml`, PolyMD serves and embeds them directly. If only a `.md` source exists, PolyMD gracefully degrades (showing an informative fallback instead of crashing).
- The `polymd build-slides <dir>` CLI command wraps Marp CLI locally for authors who have Node.js/Marp installed.
- `polymd init <dir>` scaffolds ready-to-use **Forgejo Actions** (`.forgejo/workflows/build-slides.yml`) and **GitHub Actions** (`.github/workflows/build-slides.yml`) workflows so course repositories automatically compile and publish/commit slide artifacts on push.

## Consequences

- **Positive**: Fast Docker builds, low memory footprint (~150 MB image), predictable slide rendering identical to the author's CI output.
- **Negative**: Course authors without CI must run `polymd build-slides` before pushing updated slides (or wait for the CI workflow to run).
- **Future option**: An optional `polymd:full` image or HTML-only runtime builder can be added later without changing `course.yaml`.
