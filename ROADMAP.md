# PolyMD Roadmap

This roadmap tracks **PolyMD**'s public product milestones.

- **Releases**: [GitHub Releases](https://github.com/draner/PolyMD/releases)
- **Announcements & ideas**: [GitHub Discussions](https://github.com/draner/PolyMD/discussions)
- **Detailed change history**: [`CHANGELOG.md`](CHANGELOG.md)
- **Report a bug or request a feature**: [GitHub Issues](https://github.com/draner/PolyMD/issues)

## Status Legend

- **Done** — Implemented and merged on `main`.
- **In Progress** — Actively being worked on for the current milestone.
- **Planned** — Committed to the milestone scope, not yet started.

---

## `v0.1.0` — Initial MVP (`Done`)

The first complete, self-hostable release of PolyMD capable of hosting multiple Git-backed Markdown courses with progressive release, server-graded quizzes, and bilingual offline-first rendering.

| Area | Summary | Status |
| --- | --- | --- |
| Foundation & Specs | Architecture blueprint, ADRs, domain glossary, `polymd.yaml` / `course.yaml` / document format specs, and initial CLI package skeleton. | **Done** |
| Configuration Schemas | Pydantic v2 validation and loader for `polymd.yaml` and `course.yaml`, environment variable settings, and safe path traversal guards. | **Done** |
| Persistence Layer | SQLAlchemy 2.x + Alembic database layer scoped by `course_slug` (SQLite default, PostgreSQL-ready via `DATABASE_URL`). | **Done** |
| Markdown Engine | Renderer and parsers for all 8 document types: `lesson`, `slides`, `lab`, `solution`, `quiz`, `page`, `collection`, and `report`. | **Done** |
| Course Synchronization | Multi-course Git clone/pull service, local `path:` authoring loader, and secret-authenticated push webhooks. | **Done** |
| Access Control | Zero-registration Super-Admin and per-course `public`/`password` auth modes, HMAC-signed cookies, and anti-bruteforce protection. | **Done** |
| Web UI, i18n & A11y | Multi-course FastAPI interface with Drip Content, Exam Mode, full-text search, FR/EN i18n, WCAG accessibility, and vendored offline assets. | **Done** |
| Unified CLI | `polymd init` (scaffolding Forgejo & GitHub Marp CI workflows), `polymd validate`, `polymd serve`, and `polymd build-slides`. | **Done** |
| Packaging & Demo | Sample demo course covering all 8 document types, lightweight Docker/Coolify packaging, and automated CI quality gates. | **Done** |

> [!NOTE]
> Milestone pre-releases (`v0.1.0-alpha.x`, `v0.1.0-beta.x`, `v0.1.0-rc.x`) may be published on [GitHub Releases](https://github.com/draner/PolyMD/releases) as major areas become testable.

---

## `v0.2.0` — Post-MVP & Authoring Ergonomics (`Done`)

Implemented and released on `main`:

- Privacy-preserving **Gradebook** and per-quiz analytics (**Score Aggregation Policy** `best`/`latest`/`first`, distractor breakdowns, archived quiz visibility, single-submission deletion) plus Excel-ready CSV and structured JSON exports (see [ADR-0007](docs/adr/0007-privacy-preserving-gradebook-and-score-aggregation.md)).
- *Polytechnique Studio* default UI refresh with warm light/dark mode, declarative **Course Theme** (`accent`, `accent_dark`, `mode`, `logo`, `favicon`, offline `font`), **Course Layout** presets in `course.yaml`, and optional `platform.theme` in `polymd.yaml` (see [ADR-0008](docs/adr/0008-declarative-course-theming-and-layout.md)).
- `full` **Starter Template** in `polymd init` covering all 8 Document Types (ready to extend with lighter presets) and enhanced `polymd validate` authoring linter (offline Markdown link/image checks, WCAG AA contrast warnings, `--format text|json`, and `polymd.yaml` validation).

---

## `v0.3.0` — Swiss Academic Studio & App Shell Overhaul (`Done`)

Implemented and released on `main`:

- **Swiss Academic Studio Design System**: Pure layered CSS stack (`@layer tokens, base, layout, components, prose, admin;`), genuine vendored OFL-1.1 variable WOFF2 typography (`Newsreader`, `Inter`, `JetBrains Mono`), automated WCAG 2.1/2.2 AA contrast enforcement, conditional Mermaid/KaTeX asset loading, and complete removal of legacy monolithic CSS, vendored Tailwind CSS, and unused Alpine.js (see [`docs/design-system.md`](docs/design-system.md) and [ADR-0011](docs/adr/0011-swiss-academic-studio-design-system.md)).
- **Adaptive App Shell & Drip-Aware Course Search**: Single compact `56px` sticky topbar, persistent collapsible **Course** navigation sidebar defaulting to `layout.sidebar_collapsed` (replacing `layout.sessions_view` in pre-1.0 `course.yaml`), mobile slide-over drawer, browser-local study tracking, and `Ctrl+K` / `Cmd+K` accent-folded **Course Search**.
- **Teacher & Student UX Overhaul**: Standalone **Slide Presenter** stage and **Dual-screen Presenter Window** harmonized with Swiss Academic Studio tokens (see [ADR-0010](docs/adr/0010-slide-presenter-role-boundary-and-marp-bridge.md)); sticky quiz progress, draft autosave, remembered student names, error summaries, and inline grading feedback; URL deep-linked **Resources** and sortable **Cohort Reports**; and a three-section **Course Admin** console with per-Session bulk Drip toggles, unified **Platform Admin**, and two-tier toast/alert feedback.

---

## `v0.4.0` — In-Browser Python Notebooks & Authoring Guide (`Done`)

Implemented and released on `main`:

- **In-Browser Python Notebooks & Opt-In Pyodide Runtime**: Standard Jupyter Notebooks (`.ipynb`, `nbformat` v4) inside existing `lab` and `solution` Content Types (`notebooks.packages`, polymorphic `sessions[].lab` with optional Markdown `instructions`, `packages[]`, and mounted `files[]`, plus `.ipynb` `solution`), powered by opt-in `platform.python_runtime` (`disabled` offline read-only default | `local` air-gapped `/runtime/pyodide/` + `wheels/` | `cdn` with optional `allow_pypi`), lazy-loaded Web Worker execution (zero `COOP`/`COEP` headers), conditionally vendored CodeMirror 6 editors, strict HTML/SVG output sanitization, IndexedDB draft persistence with SHA-256 Git sync-conflict protection, `.ipynb` export, and a sticky workbench toolbar with *Clear outputs* (see [ADR-0012](docs/adr/0012-browser-python-notebooks.md)).
- **Notebook Search, Validation & Demo Showcase**: Drip-aware **Course Search** indexing of unlocked notebook Markdown cells, `polymd validate` linting for `.ipynb` structure, mounted `files[]`, package specifiers, `> 5 MB` warnings, and `local_dir` checks, plus **Demo Course Session 3 (`s3`)** (`numpy`, `matplotlib`, `tabulate`, mounted CSV, protected cells, and `.ipynb` solution) and annotated `polymd.yaml.example`.
- **Course Creation Guide**: End-to-end authoring tutorial ([`docs/guides/creating-a-course.md`](docs/guides/creating-a-course.md)) covering `polymd init`, directory conventions, all 8 Document Types, Python Notebook labs, Marp slides, `polymd.yaml` registration, and `polymd validate` troubleshooting.

---

## Future Ideas (Unscheduled)

Exploratory directions open for community feedback in [GitHub Discussions](https://github.com/draner/PolyMD/discussions):

- Optional `polymd:full` container image bundling Marp CLI / headless Chromium for runtime slide compilation (see [ADR-0003](docs/adr/0003-precompiled-marp-slides-with-ci-workflows.md)).
- Additional dynamically discovered YAML **UI Locales** beyond French and English, decoupled from fixed Markdown document syntax (see [ADR-0009](docs/adr/0009-decoupled-ui-locales-and-fixed-markdown-syntax.md)).
- Community-proposed integrations and workflow enhancements.

---

> Milestones reflect current priorities and may evolve based on user feedback.
