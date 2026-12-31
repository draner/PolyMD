# Domain Glossary

Canonical vocabulary for **PolyMD**. Use these terms consistently across code, tests, documentation, specs, and Forgejo issues. Avoid drifted synonyms listed under _Avoid_.

## Core Entities

- **Platform**: A running PolyMD server instance configured by a single `polymd.yaml` file and backed by one database (`DATABASE_URL`).
  - _Avoid_: portal engine, CMS, LMS backend.
- **Course**: An independent teaching unit loaded from a single **Course Source**, rendered at `/c/{slug}`, and identified by its **Course Slug**.
  - _Avoid_: module, class, subject (when referring to the top-level unit).
- **Course Slug**: The unique URL-safe identifier (`[a-z0-9-]+`) assigned to a Course in `polymd.yaml`. Used as the primary scoping key in URLs, local clone directories, and database tables.
  - _Avoid_: course ID, course key.
- **Course Source**: Where a Course's files live. Either a `git` source (remote repository URL, branch, optional subdirectory, optional auth env vars) or a `local` source (`path:` on the host filesystem for authoring).
  - _Avoid_: backend repo, content plugin.
- **Platform Config (`polymd.yaml`)**: The declarative YAML file describing platform-level settings and all registered Course Sources, access modes, listing visibility, and webhook secrets.
- **Course Manifest (`course.yaml`)**: The YAML file at the root of a Course (or configured `subdir`) describing its metadata, language, theme, sessions, resources, assessments, and default Drip Content state.
  - _Avoid_: syllabus config, metadata file.
- **Session**: An ordered teaching unit inside a Course (e.g., a lecture, lab session, or bonus capsule), containing optional `lesson`, `slides`, `lab`, `quiz`, and `solution` content items.
  - _Avoid_: chapter, week (unless explicitly titled that way by a course author).
- **Course Theme**: The declarative visual tokens in a **Course Manifest** (`theme:`) controlling a **Course**'s light and dark accent colors, color scheme mode (`light`, `dark`, `auto`), local branding assets, and offline typography preset.
  - _Avoid_: stylesheet, CSS skin.
- **Course Layout**: The declarative presentation settings in a **Course Manifest** (`layout:`) controlling the default collapsed state of the **Course** navigation sidebar (`sidebar_collapsed`) and reading aids (table of contents, durations, default tab, and content width).
  - _Avoid_: template config, theme override.
- **Starter Template**: A packaged blueprint scaffolded by `polymd init` containing a valid **Course Manifest**, sample **Document Types**, and Marp CI workflows.
  - _Avoid_: boilerplate, skeleton repo.
- **UI Locale**: A dynamically discovered translation catalog providing localized web interface strings for the **Platform** and **Courses**, decoupled from the fixed Markdown syntax of **Document Types**.
  - _Avoid_: language pack, i18n bundle.

## Content & Document Types

- **Document Type**: One of the 8 standardized, optional Markdown formats defined in `docs/specs/document-formats.md`: `lesson`, `slides`, `lab`, `solution`, `quiz`, `page`, `collection`, and `report`.
- **Content Type**: The 5 toggleable elements of a Session controlled by **Drip Content**: `lesson`, `slides`, `lab`, `quiz`, and `solution`.
- **Collection**: A directory of Markdown items sharing a YAML frontmatter schema (`id`, `title`, `category`, `tags`, `summary`, optional `metadata`), exposed with full-text search and category/tag filtering in the Course's Resources area.
  - _Avoid_: syllabus bank, item database.
- **Course Search**: Full-text search within a single **Course** (`GET /api/c/{slug}/search`, keyboard-driven `Ctrl+K` / `Cmd+K` palette) strictly scoped by **Access Mode**, **Role**, and **Drip Content** so locked **Sessions**, solutions, quizzes, and hidden items never leak to `student` callers.
  - _Avoid_: global search, site-wide search.
- **Cohort Report**: A folder containing a cohort summary (`README.md`) and individual team/student report files (`report_*.md`) driven by YAML frontmatter scores and criteria, displayed under Assessments.
  - _Avoid_: evaluation dump, gradebook sheet.
- **Slide Presenter**: The standalone, full-viewport (`100dvh × 100vw`) teacher-only presentation stage at `/c/{slug}/slides/{session_id}` wrapping precompiled Marp Bespoke or static `<section class="slide">` decks behind a same-origin bridge and unified auto-hiding HUD. Restricted to `teacher` and `super-admin` **Roles** (`can_manage_course`); students receive a clean inline `16:9` preview on the **Session** `Slides` tab without presenter launch controls or `allowfullscreen`.
  - _Avoid_: projector view, fullscreen viewer.
- **Python Notebook**: A standard Jupyter Notebook (`.ipynb`, `nbformat` v4) attached to a **Session**'s `lab` or `solution` **Content Type**, rendered natively in the **Course** interface and executable in the browser when the **Python Runtime** is enabled.
  - _Avoid_: Jupyter lab, code playground, sandbox.
- **Python Runtime**: The opt-in **Platform**-level WebAssembly Python execution configuration in `polymd.yaml` (`disabled`, `local`, or `cdn`) powering browser-side execution for **Python Notebooks**.
  - _Avoid_: kernel server, WASM engine, Pyodide plugin.

## Progressive Release & Evaluation

- **Drip Content**: The per-Course, per-Session visibility matrix controlling which Content Types are currently accessible to `student` users.
- **Exam Mode**: A bulk Drip Content preset for a Course that unlocks only `quiz` content types and hides `lesson`, `slides`, `lab`, and `solution` content types.
- **Quiz Submission**: A persisted, server-graded attempt by a student on a session quiz or final exam, scoped by `course_slug` and identified by a **Normalized Student Key**.
- **Normalized Student Key**: A canonical, accent-stripped, lowercased, token-sorted form of a student's full name used to deduplicate single-attempt exams and group statistics consistently.
- **Gradebook**: The consolidated per-**Course** matrix mapping each student (by **Normalized Student Key**) to their retained **Quiz Submission** scores across configured quizzes, completion count, averages, and optional **Cohort Report** score.
  - _Avoid_: score sheet, student ledger, results table.
- **Score Aggregation Policy**: The rule (`best`, `latest`, or `first`) selecting which **Quiz Submission** represents a student's score on a multi-attempt quiz when computing **Gradebook** rows and per-quiz statistics.
  - _Avoid_: deduplication strategy, attempt filter.

## Access & Visibility

- **Listing Visibility**: Whether a Course appears on the root catalog page `/` (`listed: true`) or is reachable only via its direct URL `/c/{slug}` (`listed: false` / `unlisted`).
- **Access Mode**: A Course's authentication policy declared in `polymd.yaml`:
  - `public`: open read access without a password; full name is requested only when submitting a quiz.
  - `password`: requires a course password (referenced via env vars) before viewing course content.
- **Role**: One of the 4 session roles (with no user accounts or sign-up):
  - `super-admin`: platform operator authenticated via `POLYMD_ADMIN_KEY`; manages all Courses, Git syncs, and global views.
  - `teacher`: course instructor authenticated via the course's `teacher_password_env`; manages Drip Content and quiz statistics/exports for that Course.
  - `demo`: reviewer role authenticated via the course's `demo_password_env`; read-only access bypassing Drip Content locks for that Course.
  - `student`: learner subject to the Course's Access Mode and Drip Content matrix.

## Synchronization

- **Sync State**: Persisted metadata per `course_slug` tracking the last synchronization attempt, active Git commit SHA, timestamp, status (`ok`, `error`, `local`), and optional error message.
- **Webhook Secret**: Environment-variable-referenced secret used to authenticate incoming Git push webhook requests to `POST /api/webhooks/sync/{slug}`.
