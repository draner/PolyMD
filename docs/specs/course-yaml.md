# Specification: `course.yaml` (Course Manifest)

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
  accent: "#1e3a8a" # Optional hex accent color

defaults:
  # Initial Drip Content state applied when no database state exists yet
  first_session_open: true # Opens lesson/slides/lab/quiz (keeps solution locked)
  unlock_all: false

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
| `defaults.first_session_open` | `bool` | No (`true`) | When initializing Drip Content, open the first session's `lesson`, `slides`, `lab`, and `quiz` (leaving `solution` locked). |
| `defaults.unlock_all` | `bool` | No (`false`) | When initializing Drip Content, unlock all sessions and content types. |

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
| `lab` | `string \| null` | No | Relative path to a `lab` Markdown file. |
| `quiz` | `string \| null` | No | Relative path to a `quiz` Markdown file. |
| `solution` | `string \| null` | No | Relative path to a `solution` Markdown file. |

### `resources` (Optional)

- `pages[]`: List of `{ id, title, description?, file }` referencing `page` Markdown files. `id` must match `^[a-z0-9_-]+$` and be unique within `pages`.
- `collections[]`: List of `{ id, title, description?, dir, category_label? }` referencing directories of `collection` Markdown items. `id` must match `^[a-z0-9_-]+$` and be unique within `collections`.

### `assessments` (Optional)

- `rubric`: Relative path to a `page` Markdown file describing the grading rubric.
- `peer_review`: Relative path to a `page` Markdown file describing a peer-review protocol.
- `final_exam`: Relative path to a `quiz` Markdown file used as the summative final exam.
- `reports`: `{ dir, title? }` pointing to a `report` directory containing `README.md` and `report_*.md`.

### Path Validation Rules

All declared file and directory paths (`sessions[].lesson`, `sessions[].slides.*`, `sessions[].lab`, `sessions[].quiz`, `sessions[].solution`, `resources.pages[].file`, `resources.collections[].dir`, `assessments.rubric`, `assessments.peer_review`, `assessments.final_exam`, `assessments.reports.dir`) must be non-empty relative paths without null bytes, absolute prefixes (POSIX `/`, Windows drive letters, or UNC paths), or `..` parent traversal segments. Backslash separators (`\`) are normalized to `/`.
