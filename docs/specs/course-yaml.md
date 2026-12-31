# Specification: `course.yaml` (Course Manifest)

> New to authoring courses? See the end-to-end tutorial in [`../guides/creating-a-course.md`](../guides/creating-a-course.md); this file is the normative field reference.

Every Course Source must provide a `course.yaml` file at its root (or configured `subdir`). All relative file paths inside `course.yaml` are resolved relative to the directory containing `course.yaml` and cannot escape it.

Every content section (`slides`, `lab`, `quiz`, `solution`, `resources`, `assessments`) is **optional**. Unconfigured sections are automatically hidden from the UI.

---

## Full Annotated Example

```yaml
schema_version: "1"

title: "Introduction to Python Engineering"
code: "CS-101"
subtitle: "From fundamentals to tested packages"
description: >
  A hands-on 6-hour course covering modern Python tooling, testing,
  documentation, and clean architecture.
organization: "Open Engineering Department"
duration: "6h"
language: "en" # "en" | "fr"
repo_url: "https://git.example.org/org/intro-python" # Optional link in footer/header

theme:
  accent: "#1e3a8a" # Optional 6-digit hex accent color
  accent_dark: "#60a5fa" # (v0.2.0) Optional dark-mode hex accent (auto-lightened WCAG AA fallback if omitted)
  mode: "auto" # (v0.2.0) "light" | "dark" | "auto" (user override persisted in localStorage)
  logo: "assets/logo.svg" # (v0.2.0) Optional course-confined relative image path
  favicon: "assets/favicon.svg" # (v0.2.0) Optional course-confined relative icon path
  font: "editorial" # (v0.2.0) "sans" | "serif" | "editorial" (100% offline font stacks)

layout: # (v0.2.0 / evolved) Optional declarative Course Layout settings
  sidebar_collapsed: false # Default desktop state of the collapsible Course sidebar
  show_toc: true # Show sticky scrollspy table of contents on lesson/solution views
  show_durations: true # Show duration badges on course and session views
  default_tab: null # Optional initial tab: "lesson" | "slides" | "lab" | "quiz" | "solution"
  content_width: "standard" # "standard" | "wide"

defaults:
  # Initial Drip Content state applied when no database state exists yet
  first_session_open: true # Opens lesson/slides/lab/quiz (keeps solution locked)
  unlock_all: false

notebooks: # Optional course-level Python Notebook settings
  packages: [] # Default Pyodide/pure-Python package specifiers merged with session labs

sessions:
  - id: "s1"
    label: "Session 1" # Optional display badge (defaults to "Session {index}" / "Séance {index}")
    title: "Tooling, Types, and Project Layout"
    subtitle: "uv, pyproject.toml, ruff, mypy"
    duration: "2h"
    lesson: "lessons/01_tooling.md"
    slides:
      source: "slides/session_01.md"
      html: "slides/session_01.html"
      pdf: "slides/session_01.pdf"
    lab: "labs/01_tooling_lab.md"
    quiz: "assessments/session_01_quiz.md"
    solution: "solutions/session_01_solution.md"

  - id: "bonus-cli"
    label: "Bonus"
    title: "Building CLI Tools"
    subtitle: "Typer, Rich, and packaging"
    duration: "1h30"
    lesson: "lessons/bonus_cli.md"
    solution: "solutions/bonus_cli_solution.md"

  - id: "s2-notebook"
    title: "Interactive Python Notebook Lab"
    lab: # Polymorphic: .md string, .ipynb string, or structured object
      notebook: "labs/02_analysis.ipynb"
      instructions: "labs/02_instructions.md" # Optional Markdown instructions & Starter Kit
      packages: ["matplotlib"] # Merged deduplicated after notebooks.packages
      files: ["labs/data/sample.csv"] # Optional relative non-dotfile paths
    solution: "solutions/02_analysis_solution.ipynb" # Accepts .md or .ipynb

resources:
  pages:
    - id: "cheatsheet"
      title: "Quick Reference Cheatsheet"
      description: "Essential commands and patterns at a glance."
      file: "docs/cheatsheet.md"
  collections:
    - id: "references"
      title: "Reference Library"
      description: "Searchable catalog of domain notes and specifications."
      dir: "data/references"
      category_label: "Category"

assessments:
  rubric: "assessments/rubric.md"
  peer_review: "assessments/peer_review.md"
  final_exam: "assessments/final_exam.md"
  reports:
    dir: "evaluations/2026"
    title: "Cohort 2026 Evaluation Reports"
```

---

## Field Reference

### Top-Level Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `schema_version` | `string` | No (`"1"`) | Manifest schema version. |
| `title` | `string` | Yes | Course display title. |
| `code` | `string` | No (`""`) | Short course code badge (e.g., `"CS-101"`). |
| `subtitle` | `string` | No (`""`) | Concise tagline shown under the title. |
| `description` | `string` | No (`""`) | Course overview paragraph shown on `/c/{slug}`. |
| `organization` | `string` | No (`""`) | School, department, or author credit shown in header/footer. |
| `duration` | `string` | No (`""`) | Total duration label (e.g., `"15h"`). |
| `language` | `"en" \| "fr"` | No (`"en"`) | UI language for this course. |
| `repo_url` | `string \| null` | No (`null`) | Optional public repository link. |
| `theme.accent` | `string` | No (`"#1e3a8a"`) | Valid 6-digit hex color used for primary accents. |
| `theme.accent_dark` | `string \| null` | No (`null`) | `(v0.2.0)` Optional 6-digit hex accent used in dark mode. When omitted, PolyMD computes a deterministic WCAG AA auto-lightened fallback. |
| `theme.mode` | `"light" \| "dark" \| "auto"` | No (`"auto"`) | `(v0.2.0)` Default color scheme mode; users can override it client-side (persisted in `localStorage`). |
| `theme.logo` | `string \| null` | No (`null`) | `(v0.2.0)` Optional relative path to a local course logo asset (confined to the course root). |
| `theme.favicon` | `string \| null` | No (`null`) | `(v0.2.0)` Optional relative path to a local course favicon asset (confined to the course root). |
| `theme.font` | `"sans" \| "serif" \| "editorial"` | No (`"editorial"`) | `(v0.2.0)` Offline-first typography preset (zero external font CDNs). |
| `layout.sidebar_collapsed` | `bool` | No (`false`) | Default collapsed state of the collapsible Course navigation sidebar on desktop (learners can toggle and persist their preference in `localStorage`). |
| `layout.show_toc` | `bool` | No (`true`) | `(v0.2.0)` Display the sticky scrollspy table of contents on `lesson` and `solution` views. |
| `layout.show_durations` | `bool` | No (`true`) | `(v0.2.0)` Display duration metadata on course and session views. |
| `layout.default_tab` | `"lesson" \| "slides" \| "lab" \| "quiz" \| "solution" \| null` | No (`null`) | `(v0.2.0)` Optional default tab opened on a session view when configured and unlocked. |
| `layout.content_width` | `"standard" \| "wide"` | No (`"standard"`) | `(v0.2.0)` Reading column width preset for long-form content. |
| `defaults.first_session_open` | `bool` | No (`true`) | When initializing Drip Content, open the first session's `lesson`, `slides`, `lab`, and `quiz` (leaving `solution` locked). |
| `defaults.unlock_all` | `bool` | No (`false`) | When initializing Drip Content, unlock all sessions and content types. |
| `notebooks.packages` | `list[string]` | No (`[]`) | Default Python package specifiers (PEP 440-style name + optional version constraint; URLs and shell metacharacters rejected) merged with session notebook labs in first-seen order without duplicates. |

### `sessions[]`

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | `string` | Yes | Unique URL-safe session identifier (`^[a-z0-9_-]+$`). |
| `label` | `string \| null` | No | Optional badge label (e.g., `"Session 1"`, `"Bonus"`). |
| `title` | `string` | Yes | Session title. |
| `subtitle` | `string` | No (`""`) | Short summary of topics covered. |
| `duration` | `string` | No (`""`) | Session duration label. |
| `lesson` | `string \| null` | No | Relative path to a `lesson` Markdown file. |
| `slides` | `object \| null` | No | `{ source?: str, html?: str, pdf?: str }` — paths to Marp files. |
| `lab` | `string \| object \| null` | No | Relative path to a `lab` Markdown file (`.md`), a standalone **Python Notebook** (`.ipynb`), or `{ notebook, instructions?, packages?, files? }`. Keeps the canonical `lab` **Content Type**. |
| `quiz` | `string \| null` | No | Relative path to a `quiz` Markdown file. |
| `solution` | `string \| null` | No | Relative path to a `solution` Markdown file (`.md`) or **Python Notebook** (`.ipynb`). When a Session also declares a **Python Notebook** `lab`, its `solution` notebook inherits the Session's merged `packages` (`notebooks.packages` + `lab.packages`) and `lab.files[]` mounts (gated by `solution` Drip Content). |

### `resources` (Optional)

- `pages[]`: List of `{ id, title, description?, file }` referencing `page` Markdown files. `id` must match `^[a-z0-9_-]+$` and be unique within `pages`.
- `collections[]`: List of `{ id, title, description?, dir, category_label? }` referencing directories of `collection` Markdown items. `id` must match `^[a-z0-9_-]+$` and be unique within `collections`.

### `assessments` (Optional)

- `rubric`: Relative path to a `page` Markdown file describing the grading rubric.
- `peer_review`: Relative path to a `page` Markdown file describing a peer-review protocol.
- `final_exam`: Relative path to a `quiz` Markdown file used as the summative final exam.
- `reports`: `{ dir, title? }` pointing to a `report` directory containing `README.md` and `report_*.md`.

### Path Validation Rules

All declared file and directory paths (`theme.logo`, `theme.favicon`, `sessions[].lesson`, `sessions[].slides.*`, `sessions[].lab`, `sessions[].lab.notebook`, `sessions[].lab.instructions`, `sessions[].lab.files[]`, `sessions[].quiz`, `sessions[].solution`, `resources.pages[].file`, `resources.collections[].dir`, `assessments.rubric`, `assessments.peer_review`, `assessments.final_exam`, `assessments.reports.dir`) must be non-empty relative paths without null bytes, absolute prefixes (POSIX `/`, Windows drive letters, or UNC paths), or `..` parent traversal segments. Backslash separators (`\`) are normalized to `/`. Notebook paths (`.ipynb`), `instructions`, and `files[]` additionally reject dotfile path segments (e.g., `.env`, `.secret.ipynb`).

### Declarative Theming Constraints (`v0.2.0`)

All `theme` and `layout` keys remain optional under `schema_version: "1"` for backward compatibility with `v0.1.0` manifests, except `layout.sessions_view`, which was removed in favor of the unified editorial syllabus and `layout.sidebar_collapsed`. Declaring `layout.sessions_view` or any unknown key inside `layout` or `theme` fails validation immediately with a reference to [ADR-0008](../adr/0008-declarative-course-theming-and-layout.md). Arbitrary `custom_css`, custom JavaScript, and Jinja2 template overrides inside course repositories are intentionally disallowed (see ADR-0008). `theme.logo` and `theme.favicon` must point to relative file paths (`.` is rejected).

`polymd validate <course_dir>` enforces these authoring rules offline (with optional `--strict` and `--format text|json`, plus `--course` override):
- **Theme assets**: Verifies declared `theme.logo` and `theme.favicon` exist as files inside the course root (`missing_theme_asset` / `path_traversal` errors with hints).
- **WCAG AA contrast (`>= 4.5:1`)**: Checks `theme.accent` against light surface `#ffffff` (and white button ink) and explicitly declared `theme.accent_dark` against dark surface `#1c1b18` (and `accessible_ink()` button text), emitting warnings (`low_contrast_accent`, `low_contrast_accent_dark`, `low_contrast_accent_dark_ink`) with ratio and suggested-hex hints (exit code `1` under `--strict`). When `theme.accent_dark` is omitted, no dark-accent warning is emitted because PolyMD computes an automatic WCAG AA lightened fallback.
- **Relative Markdown links & local images**: Scans manifest-referenced documents (and `.md` files inside declared `collections` and `reports` directories) offline, skipping YAML frontmatter, fenced code blocks (`` ``` `` / `~~~`), inline code spans, pure `#` anchors / `?query` references, and external URI schemes (`http://`, `https://`, `mailto:`, `tel:`, `data:`, etc.). Missing targets emit `broken_link` / `broken_image` errors and targets escaping the course root (including symlinks and absolute/Windows drive paths) emit `path_traversal` errors with 1-based line numbers and actionable hints. Unreferenced/orphan `.md` files are NOT warned about by default.
- **Python Notebooks (`.ipynb`)**: Validates every notebook referenced by `sessions[].lab` and `sessions[].solution` for course-root path confinement (`path_traversal`), existence (`missing_file`), UTF-8/JSON integrity, `nbformat == 4`, and valid `cells` / `cell_type` / `source` structure (`invalid_notebook` errors with hints). Checks every `sessions[].lab.files[]` entry for path confinement (`path_traversal`) and existence (`missing_notebook_file` errors), rejects invalid `notebooks.packages[]` and `sessions[].lab.packages[]` specifiers (`invalid_course_manifest`), scans optional `sessions[].lab.instructions` as a Markdown lab document, and emits an `oversized_notebook` warning (failing `--strict`) when a notebook exceeds `5 MB`.
