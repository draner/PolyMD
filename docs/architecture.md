# PolyMD Architecture

This document describes the architecture for PolyMD `v0.4.0`. Key design choices are captured in [`docs/adr/`](adr/).

---

## 1. High-Level Component Diagram

```mermaid
flowchart LR
    subgraph Sources["Course Sources (ADR-0001)"]
        GitA["Git Repo A (public/private)"]
        GitB["Git Repo B (public/private)"]
        Local["Local Directory (path:)"]
    end

    subgraph Platform["PolyMD Server (FastAPI)"]
        Config["Config Loader<br/>(polymd.yaml & course.yaml)"]
        Sync["Git Sync Service<br/>(startup / admin / webhook)"]
        Parser["Markdown Engine,<br/>8 Document Parsers & Notebooks"]
        Auth["Auth & Security<br/>(HMAC cookies, rate limit)"]
        Web["Web UI & API<br/>(Jinja2 + FR/EN i18n)"]
        DB["Repository Layer<br/>(SQLAlchemy 2.x + Alembic)"]
    end

    Static["Vendored Offline Assets<br/>(WOFF2 Fonts, Layered CSS,<br/>Lucide, KaTeX, Mermaid, CodeMirror 6)"]
    Store[("SQLite (default)<br/>or PostgreSQL<br/>(DATABASE_URL)")]

    GitA -->|clone / pull| Sync
    GitB -->|clone / pull| Sync
    Local -->|direct read| Config
    Sync -->|checkout dir| Config
    Config --> Parser
    Sync --> DB
    Parser --> Web
    Auth --> Web
    DB --> Web
    DB --> Store
    Static --> Web
```

---

## 2. Package Layout

```text
src/polymd/
├── __init__.py          # Package version
├── cli.py               # Typer CLI (init, validate, serve, build-slides)
├── config/              # Pydantic schemas & loaders (polymd.yaml, course.yaml)
├── db/                  # SQLAlchemy models, repositories, Alembic migrations
├── sync/                # Git clone/pull runner, local source adapter, webhook verifier
├── markdown/            # Renderer (alerts, Mermaid, KaTeX, Pygments, Base64), 8 parsers & notebook.py (nbformat v4)
├── auth/                # Cookie signing, role resolution, anti-bruteforce, rate limiter
├── i18n/                # FR / EN translation catalogs and lookup helpers
├── web/                 # FastAPI app, routes, Jinja2 templates, vendored static assets
└── templates_scaffold/  # Packaged Starter Templates (<template>/<lang>/, e.g. full/en, full/fr) + non-dot .gitignore and Marp CI workflows materialized on `polymd init`
```

---

## 3. URL Routing Map

| Route | Auth / Role | Purpose |
|---|---|---|
| `GET /healthz` | Public | Lightweight container healthcheck (`200 OK`). |
| `GET /runtime/pyodide/{asset_path:path}` | Public (`local` mode only) | Serve self-hosted Pyodide runtime assets strictly confined to `platform.python_runtime.resolved_local_dir` (`404` when `mode != "local"` or missing; `403` on traversal, dotfiles, `.git`, escaping symlinks, or symlinks targeting dotfiles). Emits explicit `.wasm` (`application/wasm`), `.js`/`.mjs` (`text/javascript`), and `.json` (`application/json`) media types plus `Cache-Control: public, max-age=86400`. |
| `GET /platform/theme/logo` | Public | Serve optional `platform.theme.logo` confined relative to `polymd.yaml` (`403` on dotfiles, traversal, or escaping symlinks; `404` if unset/missing). |
| `GET /platform/theme/favicon` | Public | Serve optional `platform.theme.favicon` confined relative to `polymd.yaml` (`403` on dotfiles, traversal, or escaping symlinks; `404` if unset/missing). |
| `GET /` | Public | Platform catalog listing all courses with `listed: true`. |
| `GET /login` / `POST /login` | Public | Super-Admin sign-in portal (`POLYMD_ADMIN_KEY`). |
| `GET /logout` | Any | Clear `polymd_admin_session` cookie (supports `?course=<slug>` for a single course cookie or `?all=1` to clear all course cookies). |
| `GET /admin` | `super-admin` | Global console (**Swiss Academic Studio**): unified metrics cards, all `listed` and `unlisted` Courses, Sync State badges, manual sync triggers (`/static/js/admin-platform.js`), and two-tier feedback (auto-dismissing toasts + persistent dismissible error alerts); redirects unauthenticated requests (`303` to `/login?next=/admin`) and returns `403` for course-scoped roles. |
| `POST /api/admin/sync/{slug}` | `super-admin` | Trigger serialized Course sync and invalidate cached manifest (`401` when unauthenticated; `403` for course-scoped roles). |
| `POST /api/webhooks/sync/{slug}` | Webhook Secret | Secured Git push webhook endpoint: rate-limited (`429`), constant-time signature verification (`403` unconfigured / `401` invalid), serialized sync, and manifest cache invalidation. |
| `GET /c/{slug}` | Course Access Mode | Course home (**Swiss Academic Studio**): single compact topbar, persistent collapsible **Course** navigation sidebar (desktop rail with `localStorage` persistence defaulting to `layout.sidebar_collapsed`; accessible slide-over drawer on mobile), editorial **Syllabus & Resume** landing with one primary Resume/Start CTA, one-click Content Type launch chips, separated instructor-published **Drip Content** progress vs optional browser-local study tracking, subtle **Role** banner, teacher-only **Slide Presenter** launch actions, and `layout.show_durations` toggle. |
| `GET /c/{slug}/login` / `POST /c/{slug}/login` | Public | Course login (`password` mode: student/demo/teacher passwords; also accessible on `public` courses for `teacher`/`demo` elevation). |
| `GET /c/{slug}/session/{session_id}` | Course Access Mode | Unified session view with compact header (badge, optional duration & active document summary), top reading-progress bar, segmented ARIA tabs (distinct crimson `solution`), responsive right-hand sticky scrollspy TOC (mobile collapsible `<details>`), Lab Starter Kit (copyable quick commands + downloads), inline 16:9 slide preview (student embed guard), full-title Previous/Next session pagination, and persistent collapsible Course sidebar; honors `layout.show_toc`, `layout.show_durations`, `layout.content_width`, `layout.default_tab`, and `layout.sidebar_collapsed` (`?tab=` overrides). Notebook tabs conditionally load vendored CodeMirror 6 + notebook JS (`needs_notebook`) and embed a non-executable `<script type="application/json" data-notebook-config>` payload with `runtimeBaseUrl` (`null` in `disabled` mode, `/runtime/pyodide/` in `local` mode, pinned trailing-slash CDN URL in `cdn` mode), `workerUrl` (`null` when `disabled`, `/static/js/pyodide-worker.js` otherwise), `allowPypi`, merged `packages`, mounted `files[]` (`{path, url}`), `sourceSha256`, initial cells, and localized strings without emitting external CDN URLs when `mode == "disabled"`. |
| `GET /c/{slug}/session/{session_id}/notebook/{role}/files/{file_path:path}` | Course Access Mode + Drip (`lab` / `solution`) | Serve an explicitly declared mounted `files[]` entry for an active **Python Notebook** (`role` strictly `"lab"` or `"solution"`; `solution` notebooks inherit the same Session's `lab.files[]` allowlist under `solution` Drip Content; `404` otherwise or when the notebook is not configured / declared file is missing). Redirects unauthenticated `password` **Course** requests (`303`), enforces **Drip Content** for `role` (`403` for locked `student` requests; bypassed by `demo`/`teacher`/`super-admin`), rejects undeclared course files (`403`), and enforces strict course-root confinement (`403` on traversal, dotfiles, `.git`, escaping symlinks, or symlinks targeting dotfiles). Emits explicit `.csv` (`text/csv`) and runtime media types consistently across OSes. |
| `GET /c/{slug}/slides/{session_id}` | `teacher` or `super-admin` | Standalone full-viewport (`100dvh × 100vw`) **Slide Presenter** stage (`slides_viewer.html`, `fonts.css`, `tokens.css`, `slide-presenter.css`, `slide-presenter-bridge.js`, `slide-presenter.js`) inheriting the active **Course Theme** dark accent (`--accent-dark`/`--accent-dark-ink`), `data-font` preset, and offline variable fonts with `>= 36px` desktop / `>= 44px` touch HUD controls. Wraps precompiled `.html` via a shared same-origin capture-phase bridge (Marp Bespoke + static `<section class="slide">` fallback) with one auto-hiding HUD, overview popover, native Fullscreen (`F`), ephemeral in-memory classroom tools (normalized `[0..1]` `<canvas>` annotations with pen/highlighter/arrow/eraser/colors/widths/undo/redo/clear, virtual laser pointer `L`, blackout `B` / whiteout `W` curtains, elapsed timer, and focus-trapped `?` shortcuts modal), Dual-screen Presenter Window launch (`P`), PDF download, and localized fallback when only `.md` source exists. Redirects unauthenticated `password` **Course** requests (`303`); returns `403` for `student`, `demo`, and anonymous visitors; allows managers to present drip-locked decks with a subtle indicator ([ADR-0010](adr/0010-slide-presenter-role-boundary-and-marp-bridge.md)). |
| `GET /c/{slug}/slides/{session_id}/presenter` | `teacher` or `super-admin` | Standalone **Dual-screen Presenter Window** (`slides_presenter.html`, `fonts.css`, `tokens.css`, `slide-presenter.css`, `slide-presenter-bridge.js`, `slide-presenter-window.js`) inheriting the active **Course Theme** dark accent (`--accent-dark`/`--accent-dark-ink`), `data-font` preset, and offline variable fonts, synced bidirectionally with the **Slide Presenter** stage over a course+session-scoped same-origin `BroadcastChannel` (zero server state, zero `localStorage`, zero external CDNs). Renders four synced panels: clean **Current slide** preview, **Next slide** preview (with end-of-deck state on the final slide), Marp **Speaker notes** (`.bespoke-marp-note`) with `A-`/`A+` font-size scaling and localized empty state, and elapsed classroom timer (start/pause/reset) + live wall clock + remote prev/next/blackout/whiteout controls. Enforces the same **Access Mode** (`303`), `can_manage_course` (`403`), Drip-lock bypass indicator, and uncompiled `.md`-only fallback as `/slides/{session_id}`. |
| `GET /c/{slug}/slides/{session_id}/raw` | Course Access Mode + Drip (`slides`) | Serve precompiled Marp `.html` directly (`text/html`) for same-origin iframe embedding, injecting `<base href="/c/{slug}/slides/{session_id}/assets/">` when no `<base>` tag is present. Non-managers (`student`, `demo`, anonymous) receive `403` on `?view=presenter` and have `.bespoke-marp-note` speaker-note `<div>` elements stripped server-side. Optional `?embed=preview` hides Marp's native fullscreen/presenter controls and injects `/static/js/slide-embed-guard.js` (capture-phase blocker for `p`/`f`/`F11`/`o`) for student inline previews; `?embed=presenter` suppresses `.bespoke-marp-osc` inside the **Slide Presenter**. |
| `GET /c/{slug}/slides/{session_id}/assets/{asset_path:path}` | Course Access Mode + Drip (`slides`) | Serve relative slide images/assets strictly confined to the slides directory and course root (`403` on traversal/symlink escape). |
| `GET /c/{slug}/theme/logo` | Course Access Mode | Serve optional course `theme.logo` confined to the course root (`403` on dotfiles, traversal, or escaping symlinks; `404` if unset/missing). |
| `GET /c/{slug}/theme/favicon` | Course Access Mode | Serve optional course `theme.favicon` confined to the course root (`403` on dotfiles, traversal, or escaping symlinks; `404` if unset/missing). |
| `GET /c/{slug}/assets/{asset_path:path}` | Course Access Mode | Serve course-confined static assets referenced by rendered Markdown documents (`403` on dotfiles, `.git`, traversal, or symlink escape); rendered HTML rewrites local relative `<img src="...">` paths to this route. |
| `GET /c/{slug}/resources` | Course Access Mode | Optional resource `page` docs and searchable/filterable `collection` explorers (**Swiss Academic Studio**) with `?tab=...&item=...` URL deep-linking, History API Back/Forward sync, and mobile master-to-detail **Back to list** navigation (`resources-explorer.js`). |
| `GET /c/{slug}/assessments` | Course Access Mode | Optional `rubric`, `peer_review`, interactive `final_exam`, and `report` dashboard with `?view=...&team=...` URL deep-linking (History API sync), sortable Cohort Report leaderboard (`aria-sort` + polite live announcements), and quick team navigation (back to overview, dropdown switcher, prev/next team buttons). |
| `GET /c/{slug}/admin` | `teacher` or `super-admin` | Course console (**Swiss Academic Studio**): three URL-synced keyboard-navigable sections (`?section=drip\|analytics\|sync`, plus `?tab=quiz\|gradebook\|submissions&aggregation=best\|latest\|first` with `pushState`/`popstate` history support): (1) **Drip Content** KPIs, matrix with atomic per-Session row toggles (`Publish row` / `Hide row`), enlarged icon+label Content Type toggles (`>= 36px` desktop / `>= 44px` touch), bulk presets, and JSON export/import; (2) **Analytics / Gradebook / Submissions** with a unified export control bar (Excel-FR delimiter/BOM toggle, Gradebook CSV, detailed Quiz CSV, Analytical JSON, legacy CSV), semantic quiz picker `<button>` controls, sortable **Gradebook** columns (`aria-sort`), and accessible single-submission deletion modal; (3) **Sync State** details and manual sync trigger. Powered by pure UMD `/static/js/admin-course.js` and two-tier feedback (`window.PolyMDFeedback`), zero inline `<script>` tags. |
| `GET /c/{slug}/download/session/{session_id}/lesson` | Course Access Mode + Drip (`lesson`) | Download standalone `lesson` Markdown with Base64-embedded local images. |
| `GET /c/{slug}/download/session/{session_id}/solution` | Course Access Mode + Drip (`solution`) | Download standalone `solution` Markdown with Base64-embedded local images, or the original `.ipynb` (`application/x-ipynb+json`) when `solution` is a **Python Notebook** (returns `403` when locked for students). |
| `GET /c/{slug}/download/session/{session_id}/slides.pdf` | Course Access Mode + Drip (`slides`) | Download precompiled Marp `.pdf` deck (`application/pdf`). |
| `GET /c/{slug}/download/session/{session_id}/lab/notebook` | Course Access Mode + Drip (`lab`) | Download the original `.ipynb` (`application/x-ipynb+json`) for a Session's **Python Notebook** `lab`. |
| `GET /c/{slug}/download/session/{session_id}/lab/{download_ref:path}` | Course Access Mode + Drip (`lab`) | Download declared `lab` file (by numeric index or relative path) or on-the-fly ZIP archive (`archive: true`, excluding `.venv`, `.git`, `__pycache__`, and escaping symlinks). |
| `GET /c/{slug}/download/page/{page_id}` | Course Access Mode | Download standalone Base64-embedded Markdown for a Resource `page`. |
| `GET /c/{slug}/download/collection/{collection_id}/{item_path:path}` | Course Access Mode | Download standalone Base64-embedded Markdown for a Collection item, strictly confined to the collection directory and course root (`README.md` excluded). |
| `GET /c/{slug}/download/report/{report_id}` | Course Access Mode | Download sanitized Markdown (`.md`) for a Cohort Report entry (`sanitize_report_markdown`). |
| `GET /c/{slug}/download/...` | Course Access Mode | Controlled download guard for unmatched paths; rejects path traversal attempts (`403`). |
| `POST /api/c/{slug}/quiz/submit` | Course Access Mode + Drip (`quiz`) | Server-graded session quiz submission (`quiz_id = session_id`); enforces quiz rate limit (`429`), Unicode full-name validation (`400`), Drip Content lock (`403`, bypassed by `demo`/`teacher`/`super-admin`), and `single_attempt` uniqueness (`409`). |
| `POST /api/c/{slug}/quiz/final/submit` | Course Access Mode | Server-graded final exam submission (`quiz_id = "final_exam"`, not governed by `drip_states`); enforces rate limit (`429`), full-name validation (`400`), bonus/`max_score` grading, and `single_attempt` uniqueness (`409`). |
| `GET /api/c/{slug}/search` | Course Access Mode + Drip | Drip-aware **Course Search** (`?q=...`, accent-folded multi-token matching) across unlocked Session `lesson`, `lab`, `solution` (including Markdown cells, optional `instructions`, and lab `commands` of **Python Notebooks**, excluding raw `code`/`raw` cells and outputs), `slides` titles, unlocked `quiz` titles (never answers/explanations/speaker notes), Resource `page`s, and **Collection** items; returns grouped JSON with deep-linked URLs and plain-text excerpts (`demo`/`teacher`/`super-admin` bypass Drip per **Role** rules). |
| `GET /api/c/{slug}/collections/{id}/search` | Course Access Mode | Accent-folded multi-token search and exact `category`/`tag` filtering over a course Collection (`q`, `category`, `tag`), returning rendered `html` for the 5/7 master-detail preview pane. |
| `POST /api/c/{slug}/admin/toggle` | `teacher` or `super-admin` | Toggle Drip Content item visibility and return updated summary. |
| `POST /api/c/{slug}/admin/toggle-session` | `teacher` or `super-admin` | Atomically publish or hide all configured Content Types for one Session (`session_id`, `is_visible`), strictly scoped by `course_slug` (`401` unauthenticated, `403` for `student`/`demo`/cross-course `teacher`, `404` unknown course or session); returns updated `matrix` and `summary`. |
| `POST /api/c/{slug}/admin/unlock-all` | `teacher` or `super-admin` | Unlock all configured Session Content Types for a Course. |
| `POST /api/c/{slug}/admin/lock-all` | `teacher` or `super-admin` | Lock all configured Session Content Types for a Course. |
| `POST /api/c/{slug}/admin/exam-mode` | `teacher` or `super-admin` | Enable Exam Mode (unlock only `quiz` items across all Sessions). |
| `GET /api/c/{slug}/admin/drip/export` | `teacher` or `super-admin` | Export Course Drip Content matrix as a JSON attachment (`{slug}-drip-state.json`). |
| `POST /api/c/{slug}/admin/drip/import` | `teacher` or `super-admin` | Validate and import a Drip Content JSON matrix strictly scoped to `{slug}`. |
| `POST /api/c/{slug}/admin/sync` | `teacher` or `super-admin` | Trigger serialized Course sync and invalidate cached manifest. |
| `GET /api/c/{slug}/admin/quiz/export.csv` | `teacher` or `super-admin` | Export course quiz submissions as UTF-8 RFC-4180 CSV (optional `?quiz_id=` filter; backward-compatible `v0.1.0` format). |
| `GET /api/c/{slug}/admin/analytics` | `teacher` or `super-admin` | Return structured JSON per-quiz statistics, archived flags, score distribution buckets, per-question accuracy and distractor counts, **Gradebook** matrix, and submissions (`?aggregation=best\|latest\|first&quiz_id=`). Returns `401` unauthenticated, `403` for `student`/`demo`/cross-course `teacher`, `400` on invalid `aggregation`. |
| `GET /api/c/{slug}/admin/export/gradebook.csv` | `teacher` or `super-admin` | Export **Gradebook** CSV (one row per student with per-quiz score/`%` columns, `completed`, `total_active`, `avg_attempted_pct`, `avg_all_pct`, and optional informational `cohort_report_score`; `?aggregation=best\|latest\|first&delimiter=comma\|semicolon&bom=true\|false`). |
| `GET /api/c/{slug}/admin/export/quiz.csv` | `teacher` or `super-admin` | Export per-quiz detailed CSV (one row per submission or per retained student when `aggregation` is supplied, with `Q<n>_answer`/`Q<n>_correct` columns instead of raw `answers_json`; `?quiz_id=<id>&aggregation=&delimiter=comma\|semicolon&bom=true\|false`). |
| `GET /api/c/{slug}/admin/export/analytics.json` | `teacher` or `super-admin` | Export structured analytical JSON attachment (`{slug}-analytics.json`) matching `/api/c/{slug}/admin/analytics` (`?aggregation=best\|latest\|first&quiz_id=`). |
| `DELETE /api/c/{slug}/admin/submissions/{submission_id}` | `teacher` or `super-admin` | Delete a single **Quiz Submission** strictly scoped to `{slug}` (`404` when missing or belonging to another **Course**; `200` JSON confirmation on success; no score editing or bulk wipe). |

---

## 4. Security Architecture

- **Secrets isolation**: Git credentials, webhook secrets, `POLYMD_ADMIN_KEY`, `AUTH_SECRET_KEY`, and course passwords are read exclusively from environment variables named in `polymd.yaml`. When started via `polymd serve`, local `.env` files next to `--config` and/or in the current working directory are optionally loaded with `override=False` (never overriding process environment variables and never reading from `--course` directories).
- **Production startup guard (`polymd.auth.ensure_auth_config`)**: When `ENV=production`, startup fails fast unless `POLYMD_ADMIN_KEY` is non-empty and `AUTH_SECRET_KEY` is at least 32 characters long. In `ENV=development`, an unset `AUTH_SECRET_KEY` logs a warning and generates an ephemeral random signing key.
- **Signed sessions (`polymd.auth.cookies`)**: Cookies carry a compact URL-safe Base64 JSON payload (`role`, `course_slug`, `iat`, `exp`, optional `student_name`) signed with HMAC-SHA256 (`<body>.<hex_sig>`) using `AUTH_SECRET_KEY`. Default TTL is **24 hours (`86400` seconds)**. Cookies always set `HttpOnly`, `SameSite=Lax`, and `Path=/` (so per-course cookies are sent on both `/c/{slug}/...` HTML routes and `/api/c/{slug}/...` API routes), with `Secure` enabled when `COOKIE_SECURE=true`, `ENV=production`, or `X-Forwarded-Proto: https`.
  - Platform `super-admin` cookie: `polymd_admin_session` (`course_slug: null`).
  - Per-course session cookie: `polymd_course_{slug}` (`teacher`, `demo`, or `student`).
- **Constant-time credential checks & role isolation (`polymd.auth.credentials`, `polymd.auth.access`)**: Passwords are verified with `hmac.compare_digest` over UTF-8 bytes; unset or blank environment variables never match. Course login evaluates precedence `teacher` -> `demo` -> `student` (`student` only in `password` mode; `teacher`/`demo` in both `public` and `password` modes). Course A sessions grant zero privilege on Course B; only `super-admin`, course-scoped `teacher`, and course-scoped `demo` bypass Drip Content locks.
- **Input validation & redirect safety (`polymd.auth.validators`)**: Student full names submitted on quizzes must be 3–100 characters, at least 2 words, Unicode letters with optional non-consecutive internal hyphens (`-`) or apostrophes (`'`, `’`), and no digits, symbols, or control/format characters. Internal redirect targets are checked with `is_safe_redirect_url()`.
- **Path traversal & asset confinement**: All file downloads, course/platform theme assets, slide assets, self-hosted Pyodide runtime assets (`/runtime/pyodide/...`), and notebook mounted `files[]` are decoded, validated as relative paths without traversal or dotfile segments (`.git`, `.env`, etc.), resolved against their configured root (`course_root`, `config_dir`, or `resolved_local_dir`), and rejected with `403` if they escape the root or resolve to a dotfile via symlink. Notebook mounted `files[]` additionally require explicit allowlist membership in the active notebook's `files[]` declaration.
- **Rate limiting & lockout (`polymd.auth.limiter`)**: Proxy-aware client IP extraction (leftmost non-empty `X-Forwarded-For` -> `X-Real-IP` -> direct peer host -> `"unknown"`), thread-safe in-memory anti-bruteforce login lockout (**5 consecutive failures / 900s (15 min) cooldown**, reset on success or expiry), and sliding-window rate limits (**login: 10 req / 60s**, **quiz submit: 20 req / 60s**, **webhook: 30 req / 60s**).
- **Server-side grading**: Quiz answers and scores are never trusted from the client; grading runs exclusively against parsed Markdown quiz definitions on the server.
- **Webhook verification**: `polymd.sync.verify_webhook_signature()` validates Forgejo/GitHub HMAC-SHA256 signatures (`X-Hub-Signature-256` with required `sha256=` prefix, `X-Forgejo-Signature` with optional `sha256=` prefix) as well as constant-time `Authorization: Bearer <secret>` comparison against the course's `webhook_secret_env`, rejecting unset or empty secrets immediately.
- **Git sync resilience & credential isolation**: `polymd.sync.CourseSyncService` executes Git with `shell=False`, `GIT_TERMINAL_PROMPT=0`, configurable `sync_timeout_seconds`, and per-`course_slug` locks. HTTPS tokens from `token_env` are passed via ephemeral `GIT_CONFIG_COUNT`/`GIT_CONFIG_KEY_0`/`GIT_CONFIG_VALUE_0` HTTP `extraheader` entries (never in URLs, `argv`, or `.git/config`), SSH keys use `GIT_SSH_COMMAND` with `IdentitiesOnly=yes`, `BatchMode=yes`, and `StrictHostKeyChecking=accept-new`, and `redact_secrets()` strips both raw and base64-encoded secrets from logs, errors, and persisted `last_error` fields. Failed initial clones clean up partial directories; failed subsequent pulls preserve the last good checkout and prior `commit_sha`.

---

## 5. Persistence Schema (`DATABASE_URL`)

All tables are managed by Alembic migrations under `src/polymd/db/migrations/` (also referenced by the root `alembic.ini`) and scoped by `course_slug`. Programmatic execution via `polymd.db.run_migrations(database_url)` and `polymd.db.downgrade_migrations(database_url)` resolves `script_location` relative to the `polymd.db` package so migrations work from any working directory and inside installed wheels.

- `quiz_submissions`: `id`, `course_slug`, `student_name`, `student_key` (computed deterministically by `normalize_student_key` — NFKD accent stripping, lowercasing, punctuation normalization, and lexicographic token sorting), `quiz_id`, `is_single_attempt`, `score`, `total`, `percentage`, `answers_json`, `ip_address`, `submitted_at`. Enforces uniqueness on `(course_slug, student_key, quiz_id)` when `is_single_attempt` is true via the portable partial unique index `uq_quiz_submissions_single_attempt` (`WHERE is_single_attempt = 1` on SQLite, `WHERE is_single_attempt = true` on PostgreSQL). Accessed via `QuizRepository` (raising `DuplicateSubmissionError` on single-attempt collisions, supporting `course_slug`-scoped single-submission `delete_submission()` without score editing or bulk deletion, computing backward-compatible stats/per-question accuracy, and exporting RFC-4180 UTF-8 CSV). Privacy-preserving **Gradebook**, **Score Aggregation Policy** (`best`/`latest`/`first`), per-quiz distribution/distractor analytics, archived-quiz retention, and informational **Cohort Report** matching live in `polymd.db.analytics` (`build_course_analytics`) with zero schema migrations.
- `drip_states`: `id`, `course_slug`, `session_id`, `content_type` (the 5 Session Content Types: `lesson`, `slides`, `lab`, `quiz`, `solution`), `is_visible`, `updated_at` (unique constraint `uq_drip_states_course_session_type` on `(course_slug, session_id, content_type)`). Accessed via `DripRepository` (idempotent lazy defaults initialization, visibility toggles, `unlock_all`/`lock_all`/`set_exam_mode` presets, summary counts, and JSON export/import round-trips).
- `course_sync_states`: `course_slug` (PK), `source_type` (`git` | `local`), `commit_sha`, `status` (`ok` | `error` | `local`), `last_synced_at` (UTC), `last_error`. Accessed via `SyncStateRepository`.

File-backed SQLite URLs automatically create missing parent directories and enable `PRAGMA foreign_keys=ON` and `PRAGMA journal_mode=WAL` on connect. Non-SQLite engines (e.g., `postgresql+psycopg://...`) enable `pool_pre_ping=True`.

---

## 6. Offline Frontend, Design System & Accessibility

PolyMD uses the **Swiss Academic Studio** design system documented in [`docs/design-system.md`](design-system.md) and [ADR-0011](adr/0011-swiss-academic-studio-design-system.md) (legacy `polymd.css`, `polymd.js`, vendored Tailwind CSS, unused Alpine.js, and the temporary `use_legacy_css` flag have all been removed).

- **Pure layered CSS (zero build step)**: Every standard route renders through `base.html` and loads seven modular stylesheets ordered via `@layer tokens, base, layout, components, prose, admin;` (`fonts.css`, `tokens.css`, `base.css`, `layout.css`, `components.css`, `prose.css`, `admin.css`), with zero hardcoded hex colors outside `tokens.css`. Standalone teacher-only presentation views (`slides_viewer.html`, `slides_presenter.html`) load `fonts.css`, `tokens.css`, and `slide-presenter.css`.
- **Adaptive App Shell**:
  - Single compact sticky `56px` `.sas-topbar` (brand/logo, accessible **Course** switcher dropdown showing the active course code, breadcrumb slot shown from `1536px`, **Course Search** trigger `Ctrl+K` / `Cmd+K`, **Role** badge, language pill, theme toggle, and account action).
  - Persistent collapsible **Course** navigation sidebar (`partials/course_sidebar.html`, `course-shell.js`) on **Course** views, persisting desktop collapse state in `localStorage["polymd-sidebar-collapsed"]` (defaulting to `layout.sidebar_collapsed`) and rendering as a focus-trapped slide-over drawer below `1024px`.
  - Two-tier feedback (`window.PolyMDFeedback` in `ui-feedback.js`): auto-dismissing polite bottom-right toasts (`aria-live="polite"`) for confirmations and persistent dismissible `role="alert"` banners for errors.
- **Conditional heavy runtime loading**: `polymd.markdown.detect_rich_assets(*html_fragments)` returns `(needs_mermaid, needs_katex)` by inspecting rendered HTML fragments (ignoring `<pre>`/`<code>` blocks for math delimiters). `render_template()` emits KaTeX CSS/JS and Mermaid JS only when required, and emits vendored CodeMirror 6 plus the **Python Notebook** workbench/worker scripts only when `needs_notebook` is true; on `resources.html`, all collection items are inspected so dynamic preview swaps remain supported.
- **Zero external runtime CDNs**: All frontend assets are vendored locally under `src/polymd/web/static/` and served via `/static/`:
  - `fonts/*.woff2` — OFL-1.1 variable fonts (Latin + Latin-ext, normal + italic) for `Newsreader`, `Inter`, and `JetBrains Mono` with local license notices (`OFL-*.txt`) and `font-display: swap`.
  - `vendor/codemirror/` — CodeMirror 6 Python editor IIFE bundle (`codemirror.min.js` + `LICENSE-MIT.txt`, loaded conditionally via `needs_notebook`).
  - `vendor/katex/` — KaTeX 0.16.22 with 20 local WOFF2 fonts (loaded conditionally).
  - `vendor/mermaid/mermaid.min.js` — Mermaid 11.6.0 (loaded conditionally).
  - `vendor/lucide/lucide.min.js` — Lucide icons 0.487.0.
  - `js/*.js` — Pure offline UMD modules and Web Worker script with zero inline `<script>` tags (`theme-init.js`, `ui-feedback.js`, `topbar.js`, `course-shell.js`, `course-search.js`, `session-reader.js`, `reading-progress.js`, `quiz-engine.js`, `resources-explorer.js`, `assessments-ui.js`, `admin-course.js`, `admin-platform.js`, `notebook-sanitizer.js`, `notebook-state.js`, `notebook-persistence.js`, `notebook-worker-controller.js`, `notebook-workbench.js`, `pyodide-worker.js`, `slide-embed-guard.js`, `slide-presenter-state.js`, `slide-presenter-bridge.js`, `slide-presenter.js`, `slide-presenter-window.js`).
- **Warm academic theming & typography presets**:
  - Warm academic paper light palette (`--bg-page: #fbfaf8`, `--bg-card: #ffffff`, `--ink: #1c1917`, `--border: #e5e1d8`, ochre inline code chips, olive green published/correct, crimson `#991b1b` solution accents, One-Dark `#18181b` code blocks) and warm charcoal dark mode (`[data-theme="dark"]`: `--bg-page: #141311`, `--bg-card: #1c1b18`, `--ink: #f5f3ef`, `--border: #332f29`).
  - Inline `--polymd-accent`, `--accent`, `--accent-dark` (explicit or deterministic WCAG AA fallback via `compute_accessible_dark_accent()`), `--accent-ink`, and `--accent-dark-ink` tokens honor `platform.theme` on `/`, `/login`, and `/admin`, and `course.theme` on `/c/{slug}/...`.
  - Synchronous no-flash theme initializer (`/static/js/theme-init.js`) + accessible `[data-theme-toggle]` button (`topbar.js`) resolve `localStorage["polymd-theme"]` -> `data-theme-mode` (`light | dark | auto`) -> `prefers-color-scheme`.
  - Declarative typography presets (`html[data-font="editorial" | "serif" | "sans"]`) pairing vendored `Newsreader`, `Inter`, and `JetBrains Mono` variable fonts with system fallbacks and `tabular-nums` for counters, scores, timers, and tables.
  - Course branding URLs (`/c/{slug}/theme/logo`, `/c/{slug}/theme/favicon`) are only emitted when `perms.can_view_course` is true, preventing redirect leaks on password-gated `/c/{slug}/login` pages.
- HTTP responses set `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN` (required so precompiled Marp slide HTML renders inside the **Session** preview and **Slide Presenter** `<iframe>`s), and `Referrer-Policy: strict-origin-when-cross-origin`. `Cross-Origin-Opener-Policy` and `Cross-Origin-Embedder-Policy` headers are intentionally omitted so Marp slide iframes and the **Slide Presenter** continue working without cross-origin isolation restrictions.
- Semantic HTML5 (`header`, `nav`, `main`, `aside`, `footer`), skip-to-content link targeting `#main-content`, global `scroll-padding-top` (WCAG 2.2 AA Focus Not Obscured), `>= 36px` desktop / `>= 44px` touch targets, `aria-selected` tab panels, `aria-expanded` collapsibles, `aria-live="polite"` feedback regions, `:focus-visible` outlines, and WCAG 2.1 AA contrast (`>= 4.5:1`) verified automatically by `tests/test_design_system.py`.
- Respects `prefers-reduced-motion`.

---

## 7. Internationalization (i18n)

- Platform default UI language comes from `polymd.yaml` (`default_language: en | fr`).
- Each course overrides UI language for its pages via `course.yaml` (`language: en | fr`).
- All template labels, error messages, form validations, and admin actions pull from `src/polymd/i18n/en.yaml` and `src/polymd/i18n/fr.yaml`.
