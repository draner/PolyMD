# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Zero-registration Auth & Security layer (`polymd.auth`): HMAC-SHA256 signed session cookie codec (`polymd_admin_session`, `polymd_course_{slug}`, default 24h TTL, `Path=/`, `HttpOnly`, `SameSite=Lax`, proxy-aware `Secure`), production startup secret guard (`ensure_auth_config`), constant-time credential verification (`verify_admin_key`, `verify_course_password` with `teacher` -> `demo` -> `student` precedence), strict course-scoped Role and capability resolver (`resolve_course_role`, `check_course_permissions`), Unicode student full-name validator (`validate_student_name`), proxy-aware client IP extractor (`extract_client_ip`), safe relative redirect validator (`is_safe_redirect_url`), and thread-safe in-memory anti-bruteforce lockout (`LoginLockout`, default 5 failures / 900s cooldown) and sliding-window rate limiter (`SlidingWindowRateLimiter`, login 10/60s, quiz 20/60s, webhook 30/60s).
- Multi-course synchronization layer (`polymd.sync`): `CourseSyncService`, `SyncResult`, `SubprocessRunner`, `default_subprocess_runner`, and `redact_secrets()` for shallow single-branch Git cloning, fetch/hard-reset/clean updates, per-`course_slug` thread locking, `subdir` confinement via `resolve_safe_path()`, Windows-safe ephemeral HTTPS `token_env` auth (`GIT_CONFIG_COUNT` HTTP `extraheader` with raw and base64 secret redaction), `ssh_key_env` `GIT_SSH_COMMAND` (`IdentitiesOnly=yes`, `BatchMode=yes`, `StrictHostKeyChecking=accept-new`), partial-checkout cleanup on failed initial clones, last-good-checkout and prior `commit_sha` preservation on failed updates, local Course Source validation, and `SyncStateRepository` persistence; plus `resolve_webhook_secret()` and constant-time `verify_webhook_signature()` supporting `X-Hub-Signature-256`, `X-Forgejo-Signature`, and `Authorization: Bearer`.
- Markdown engine foundation (`polymd.markdown`): safe YAML frontmatter splitter (`split_frontmatter`, `ParsedFrontmatter`, `FrontmatterError`) with LF/CRLF/CR normalization; symbol normalizer (`normalize_symbols`) and HTML renderer (`render_markdown`, `RenderedMarkdown`, `TocEntry`) supporting all 5 GitHub callout types (`NOTE`, `TIP`, `IMPORTANT`, `WARNING`, `CAUTION`), HTML-escaped Mermaid placeholders, preserved inline/display KaTeX math, Pygments-highlighted code blocks with language badges and accessible copy-button hooks, GFM tables/task lists, and deterministic unique `h2`/`h3` TOC anchors; course-root-confined Base64 standalone exporter (`embed_local_images_base64`, `export_standalone_markdown`) reusing `polymd.config.resolve_safe_path`; and typed parsers for `lesson`, `solution`, and `page` (`parse_lesson`, `parse_solution`, `parse_page`, `LessonDocument`, `SolutionDocument`, `PageDocument`, `Diagnostic`).
- Course Manifest (`course.yaml`) Pydantic v2 schema and loader (`polymd.config.course`, re-exported from `polymd.config`): `ThemeConfig`, `DripDefaultsConfig`, `SlidesConfig`, `SessionConfig` (with `configured_content_types()`), `ResourcePageConfig`, `CollectionConfig`, `ResourcesConfig`, `ReportConfig`, `AssessmentsConfig`, `CourseManifest` (with `has_resources()`, `has_assessments()`, and `get_session()`), and `load_course_manifest()`. Enforces `schema_version: "1"`, supported languages (`en`, `fr`), 6-digit hex `theme.accent`, unique URL-safe IDs (`^[a-z0-9_-]+$`), non-empty titles, and relative path confinement on all file/directory fields.
- Persistence repositories and student key helper (`polymd.db`): `normalize_student_key` (NFKD accent stripping, lowercasing, punctuation normalization, and token sorting); `QuizRepository`, `QuizSubmissionRecord`, and `QuizStats` (single-attempt `DuplicateSubmissionError` enforcement, aggregate statistics with per-question accuracy, and RFC-4180 UTF-8 CSV export); `DripRepository`, `SessionDripSpec`, and `DripSummary` (idempotent lazy defaults initialization, visibility toggles, `unlock_all`/`lock_all`/`set_exam_mode` presets, summary counts, and JSON export/import round-trips), all strictly scoped by `course_slug`.
- Configuration layer (`polymd.config`) for Platform Config (`polymd.yaml`), runtime environment settings (`POLYMD_CONFIG`, `POLYMD_ADMIN_KEY`, `AUTH_SECRET_KEY`, `DATABASE_URL`, `COOKIE_SECURE`, `ENV`, `HOST`, `PORT`), non-logging env-var secret lookup (`resolve_env_secret`), portable default SQLite URL builder (`build_default_database_url`), custom config/path exception hierarchy, and symlink-safe path confinement helpers (`validate_relative_path`, `resolve_safe_path`).
- SQLAlchemy 2.x + Alembic persistence foundation (`polymd.db`): portable engine/session factory (`create_db_engine`, `create_session_factory`) controlled by `DATABASE_URL` with automatic SQLite parent directory creation, WAL/foreign-key pragmas, and PostgreSQL `pool_pre_ping`; package-relative programmatic migrations (`run_migrations`, `downgrade_migrations`, `alembic.ini`, `0001_initial_schema`) creating `quiz_submissions` (with SQLite/PostgreSQL partial unique index for single-attempt submissions), `drip_states`, and `course_sync_states` scoped by `course_slug`; `SyncStateRepository` and `CourseSyncStateRecord`.
- Initial open-source bootstrap for **PolyMD** under the MIT License.
- Architecture Decision Records (`docs/adr/`):
  - `0001`: Multi-course hosting backed by Git repositories and local paths.
  - `0002`: Zero-registration access control with Super-Admin and per-course `public`/`password` modes.
  - `0003`: Precompiled Marp slides with bundled Forgejo Actions and GitHub Actions CI workflows.
  - `0004`: SQLAlchemy 2.x and Alembic persistence layer (SQLite default, PostgreSQL-ready).
  - `0005`: Typed Markdown documents with lightweight YAML frontmatter, FR/EN i18n, offline assets, and accessibility.
  - `0006`: Dual-forge workflow (Forgejo source of truth to GitHub Public Mirror) and public roadmap strategy.
- Public communication & governance files: `ROADMAP.md`, `CONTRIBUTING.md`, and GitHub issue templates under `.github/ISSUE_TEMPLATE/` (`bug_report.yml`, `feature_request.yml`, `config.yml`).
- Forgejo Actions workflow (`.forgejo/workflows/mirror-github.yml`) selectively mirroring `main` and `v*` release tags to the GitHub Public Mirror.
- GitHub Actions workflow (`.github/workflows/release.yml`) automatically creating or updating GitHub Releases (with pre-release detection) from `CHANGELOG.md` on `v*` tags.
- Founding specifications (`docs/specs/`): `polymd-yaml.md`, `course-yaml.md`, and `document-formats.md` covering all 8 document types (`lesson`, `slides`, `lab`, `solution`, `quiz`, `page`, `collection`, `report`).
- Architectural blueprint (`docs/architecture.md`) and single-context domain glossary (`GLOSSARY.md`).
- Agent and contributor guide (`AGENTS.md`) with mandatory documentation-sync and changelog policies.
- Engineering workflow configuration under `docs/agents/` (Forgejo `fj` issue tracker, default triage labels, domain docs rules).
- Minimal Python `src`-layout package skeleton (`src/polymd/`) with Typer CLI stubs and smoke tests.

### Changed

- Updated `README.md` to link to `ROADMAP.md`, `CONTRIBUTING.md`, GitHub Releases, and GitHub Discussions instead of the internal Forgejo backlog.
- Updated `AGENTS.md` and `docs/agents/issue-tracker.md` to document the `ROADMAP.md` update requirement and the GitHub Public Mirror intake/anti-divergence workflow.
