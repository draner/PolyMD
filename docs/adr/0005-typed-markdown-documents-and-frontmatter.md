# ADR-0005: Typed Markdown Documents, FR/EN i18n, Offline Assets, and Accessibility

- **Status**: Accepted
- **Date**: 2026-12-30

## Context

The original platform mixed course-specific features (syllabus RAG corpus filters, agent archetype catalog parser, crash-test S7 UI, cohort evaluation table regexes) into Python code and HTML templates, and loaded Alpine.js, Lucide, KaTeX, and Mermaid from external CDNs at runtime. That made it hard to reuse across arbitrary disciplines, fragile to maintain, and unusable offline or in air-gapped classrooms.

## Decision

1. **8 standardized, optional Markdown Document Types** defined in `docs/specs/document-formats.md`:
   `lesson`, `slides`, `lab`, `solution`, `quiz`, `page`, `collection`, and `report`.
   Any document type a course does not declare is cleanly omitted from navigation and tabs.
2. **Lightweight YAML frontmatter**: Structured metadata (session downloads, quiz grading/bonus/single-attempt rules, collection categories/tags, cohort report criteria and scores) lives in YAML frontmatter validated by `polymd validate` rather than brittle regex scraping of prose tables. Documents remain cleanly readable on Forgejo, GitHub, and Obsidian.
3. **Bilingual UI (FR / EN)**: All code, specs, and docs are in English. All user-facing web UI strings are loaded from a lightweight FR/EN translation catalog selected per course via `language: fr | en` (and platform default in `polymd.yaml`).
4. **100% offline / zero external runtime CDNs**: Tailwind CSS, Alpine.js, Lucide icons, KaTeX (with fonts), and Mermaid.js are vendored locally under static assets.
5. **Web accessibility baseline**: Semantic landmarks, skip-to-content link, full keyboard navigation (tabs, dialogs, quiz controls, TOC), explicit ARIA roles/states (`aria-selected`, `aria-expanded`, `aria-live`), focus-visible outlines, and WCAG AA contrast ratios.

## Consequences

- **Positive**: Any discipline can adopt PolyMD with zero Python edits; resilient offline classroom demos; accessible to keyboard and screen-reader users; maintainable, validated content contracts.
- **Negative**: Vendored frontend assets slightly increase repository size and must be updated intentionally when upgrading JS libraries.
