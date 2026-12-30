# Specification: Markdown Document Formats

PolyMD standardizes **8 optional Markdown document types** so courses stay 100% readable on Forgejo, GitHub, and Obsidian while unlocking rich web rendering, validation (`polymd validate`), search, and server-side quiz grading.

---

## Shared Markdown Conventions

All Markdown files must be **UTF-8** encoded and may include:

- **Optional YAML frontmatter** delimited by `---` lines at the top of the file (loaded strictly via `yaml.safe_load` with CRLF/CR normalization to LF; omitted or empty frontmatter resolves to `{}`, while unclosed delimiters, invalid YAML, or non-mapping roots raise `FrontmatterError`).
- **GitHub-style callout alerts**:
  ```markdown
  > [!NOTE] Optional Custom Title
  > Callout body supporting **bold**, lists, and code.
  ```
  Supported types: `NOTE`, `TIP`, `IMPORTANT`, `WARNING`, `CAUTION` (rendered as semantic `<div class="polymd-alert polymd-alert-{kind}" role="note">` blocks with escaped custom titles or default type titles).
- **Mermaid diagrams** via fenced ```` ```mermaid ```` blocks (emitted as HTML-escaped `<div class="polymd-mermaid" role="img" aria-label="Diagram"><pre class="mermaid">...</pre></div>` placeholders and rendered client-side with vendored Mermaid.js).
- **LaTeX math** via `$...$` / `\(...\)` inline and `$$...$$` / `\[...\]` display (preserved intact outside code blocks, HTML-escaped for safe parsing, and rendered with vendored KaTeX).
- **Syntax-highlighted code blocks** via fenced blocks (highlighted server-side with Pygments and wrapped with a language badge and accessible copy-to-clipboard button markup).
- **Tables & task lists** (GitHub Flavored Markdown tables and disabled task-list checkboxes).
- **Relative local images** (e.g., `![Architecture](../slides/images/arch.svg)`). When a user downloads a raw `.md` file from PolyMD, existing local raster/SVG images (`.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.svg`) outside code blocks are embedded as Base64 Data URIs while `http://`, `https://`, and `data:` URIs remain untouched and any path or symlink escaping the course root is blocked with `PathTraversalError`.

---

## 1. `lesson` — Session Lesson Sheet

Long-form course notes rendered with an automatic sticky table of contents (scrollspy over `##` and `###` headings) and a reading progress indicator.

```yaml
---
title: "Foundations of Multi-Agent Systems" # Optional override
duration: "2h" # Optional metadata
summary: "ReAct loops, tool calling, and local models." # Optional
---
```

Body uses standard Markdown starting with `# Title` (or `## Section 1`).

---

## 2. `slides` — Marp Slide Deck

Slide sources follow standard [Marp](https://marp.app/) Markdown syntax:

```yaml
---
marp: true
theme: default
paginate: true
size: 16:9
header: "CS-101 • Session 1"
footer: "Open Engineering Department"
---
```

Compiled `.html` and `.pdf` outputs declared in `course.yaml` are served directly (see [ADR-0003](../adr/0003-precompiled-marp-slides-with-ci-workflows.md)). `polymd validate` warns if a slide source has no compiled HTML/PDF yet and errors if declared HTML/PDF paths do not exist.

---

## 3. `lab` — Practical Lab / Exercise Sheet

Combines Markdown instructions with optional structured downloads and terminal commands declared in frontmatter.

```yaml
---
title: "Lab 1: CLI & Testing Setup"
commands:
  - label: "Run compliance tests"
    command: "uv run pytest -v"
  - label: "Lint and type-check"
    command: "uv run ruff check src && uv run mypy src"
downloads:
  - label: "Starter Kit (ZIP)"
    path: "starter_kit"
    archive: true # Zips the directory on the fly (excludes .venv, .git, __pycache__)
  - label: "Sample Dataset (JSON)"
    path: "data/sample.json"
    archive: false # Serves the file directly
---

## Objectives
...
```

All `downloads[].path` entries are resolved relative to the course root and blocked if they attempt path traversal.

---

## 4. `solution` — Official Solution Sheet

Same Markdown format as `lesson`, independently controlled by Drip Content (`solution` content type) so instructors can reveal corrections after a session or lab. Rendered with a distinct visual accent and downloadable as standalone `.md` with embedded Base64 images.

---

## 5. `quiz` — Formative Quiz or Summative Final Exam

Human-readable Markdown parsed into interactive, server-graded multiple-choice questions.

```yaml
---
title: "Session 1 Self-Check"
single_attempt: false # true recommended for final exams
max_score: null # Optional score cap (e.g., 20 when bonus questions exist)
bonus_from: null # Optional question number threshold; questions >= bonus_from are bonus (e.g., 21)
---

## Section A: Core Concepts

#### Question 1: Stateless vs Stateful Workflows
**What is the key difference between a static pipeline and an agentic loop?**
- [ ] A) A static pipeline cannot call Python functions.
- [x] B) An agentic loop maintains state and iterates based on tool observations.
- [ ] C) A static pipeline requires a cloud GPU.
- [ ] D) An agentic loop never uses structured schemas.

> **Answer: B**
> *Explanation:* Static pipelines execute a fixed DAG, whereas agentic loops feed observations back into the decision step.
```

### Quiz Parsing Rules

- Optional `## <Section Name>` headings group questions visually.
- Each question begins with `#### Question <N>: <Title>` (or `#### Question <N> : <Title>`).
- The prompt is the text between the heading and the first option line (outer `**...**` wrapper is stripped if present).
- Options match `- [ ] A) ...` or `- [x] B) ...` (`A`–`D`; uppercase letter).
- The correct answer is resolved from:
  1. An explicit answer blockquote matching `> **Answer: X**` (EN) or `> **Réponse exacte : X**` (FR), OR
  2. The option marked with `[x]`.
- Optional explanation blockquote matches `> *Explanation:* ...` (EN) or `> *Explication pédagogique :* ...` (FR).
- `polymd validate` verifies: unique question numbers, at least 2 options per question, exactly one valid correct answer, and non-empty prompt text.

---

## 6. `page` — Freeform Resource or Assessment Page

Standard Markdown document used for cheatsheets, guides, grading rubrics (`assessments.rubric`), or peer-review protocols (`assessments.peer_review`).

```yaml
---
title: "Project Grading Rubric"
description: "Criteria and weights out of 20 points."
---
```

---

## 7. `collection` — Searchable Document Collection

A directory of `.md` files (excluding `README.md` if present unless opted in). Each item carries lightweight YAML frontmatter used for filtering and full-text search:

```yaml
---
id: "CS-101"
title: "Algorithms and Data Structures"
category: "core"
tags: ["algorithms", "python", "complexity"]
summary: "Foundational algorithmic analysis and core data structures."
metadata:
  semester: "S1"
  credits: "6 ECTS"
  instructor: "Dr. Example"
---

## Course Description
...
```

- Required frontmatter keys: `id`, `title` (falls back to filename stem if omitted: emitted as a `warning` diagnostic in non-strict mode, or an `error` diagnostic in strict mode).
- Optional keys: `category`, `tags` (list of strings, deduplicated preserving order), `summary`, `metadata` (freeform string key-value map rendered as a compact metadata strip).
- `README.md` (case-insensitive), non-`.md` files, and subdirectories are ignored by default; every loaded file is confined to the course root (`PathTraversalError` on escape).
- Full-text search (`search_collection`) performs case-insensitive, NFKD accent-folded multi-token matching across `id`, `title`, `category`, `tags`, `summary`, `metadata` values, and body text (every query token must match), combined with exact trimmed, case-insensitive `category` and `tag` filters when non-empty.

---

## 8. `report` — Cohort Evaluation Reports

A directory containing a cohort overview (`README.md`) and individual report files (`report_*.md`). Using frontmatter eliminates fragile regex scraping of Markdown tables.

### Cohort Summary (`README.md`)

```yaml
---
cohort: "Cohort 2026"
date: "2026-12-13"
max_score: 20
criteria:
  - key: "c1"
    label: "Architecture & CI"
    max: 5
  - key: "c2"
    label: "Implementation"
    max: 10
  - key: "c3"
    label: "Tests & Docs"
    max: 5
bonus_label: "Bonus"
bonus_max: 2
checks:
  - "pytest: 120 passed"
  - "ruff: 0 errors"
---

## Cohort Observations
...
```

### Individual Report (`report_*.md`)

```yaml
---
id: "team-1"
name: "Team Alpha"
subtitle: "CLI Tooling Plugin"
members: ["Alice Martin", "Bob Dupont"]
scores:
  c1: 5.0
  c2: 9.0
  c3: 4.5
bonus: 1.0
final_score: 19.5 # Capped at max_score by PolyMD if omitted or higher
level: "Excellent"
---

## Detailed Feedback
...
```

If `final_score` is omitted, PolyMD computes `min(max_score, sum(scores.values()) + bonus)`; if `final_score` is provided and exceeds `max_score`, it is capped at `max_score`. If `README.md` is absent, a default summary (`max_score: 20.0`) is used and a `warning` diagnostic is emitted. Reports are ranked descending by `final_score` using competition ranking (`1, 1, 3` for ties), with deterministic tie-breaking by `id` then filename.

Before rendering HTML or exposing downloadable `.md`, `sanitize_report_markdown()` strips active/dangerous HTML (`<script>`, `<style>`, `<iframe>`, `<object>`, `<embed>`, `<applet>`, `<svg>`, form/metadata tags), inline `on*=` event handler attributes, and `javascript:` / `vbscript:` / `data:text/html` URLs outside fenced and inline code regions. All directory and file reads are confined to the course root (`PathTraversalError` on escape).
