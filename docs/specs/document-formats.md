# Specification: Markdown Document Formats

> New to authoring courses? See the end-to-end tutorial in [`../guides/creating-a-course.md`](../guides/creating-a-course.md); this file is the normative format reference.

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

Compiled `.html` and `.pdf` outputs declared in `course.yaml` are served directly (see [ADR-0003](../adr/0003-precompiled-marp-slides-with-ci-workflows.md)). Unquoted YAML 1.1 aspect ratios such as `size: 16:9` or `size: 4:3` are preserved as ratio strings (e.g., `"16:9"`). All declared `source`, `html`, and `pdf` paths are confined to the course root via `resolve_safe_path` (raising `PathTraversalError` on escape). `polymd validate` (via `parse_slides`) warns (`uncompiled_slides`) if a slide source exists with no compiled HTML or PDF yet, and errors (`missing_slide_source`, `missing_slide_html`, `missing_slide_pdf`) if any declared path does not exist on disk.

Marp speaker notes written as Markdown HTML comments (`<!-- ... -->`) inside a slide compile into `.bespoke-marp-note` elements in Marp Bespoke `.html` output and are discovered by the same-origin **Slide Presenter** bridge (`slide-presenter-bridge.js`, [ADR-0010](../adr/0010-slide-presenter-role-boundary-and-marp-bridge.md)). For non-manager requests (`student`, `demo`, and anonymous visitors), `GET /c/{slug}/slides/{session_id}/raw` strips `.bespoke-marp-note` speaker-note `<div>` blocks server-side and returns `403 Forbidden` for `?view=presenter`. On the **Session** `Slides` tab, students receive a clean responsive `16:9` inline preview (`?embed=preview`, hiding Marp's native fullscreen/presenter controls, loading `slide-embed-guard.js` to block native hotkeys, and omitting `allowfullscreen`) plus optional PDF downloads, while `teacher` and `super-admin` **Roles** can launch the standalone full-viewport **Slide Presenter** (`GET /c/{slug}/slides/{session_id}`) and companion **Dual-screen Presenter Window** (`GET /c/{slug}/slides/{session_id}/presenter`).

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

All `downloads[].path` entries are resolved relative to the course root via `resolve_safe_path` and raise `PathTraversalError` if they attempt path traversal or symlink escape. `archive` defaults to `false` when omitted. Missing declared download targets emit a `missing_lab_download` error diagnostic (`exists=False`), and malformed optional `commands`/`downloads` entries emit warnings (`invalid_lab_command`, `invalid_lab_download`, `invalid_frontmatter_field`) without aborting parsing.

### Python Notebooks (`.ipynb`, `nbformat` v4)

Both `sessions[].lab` and `sessions[].solution` also accept standard Jupyter Notebook files (`.ipynb`, `nbformat` v4) without introducing a 6th **Content Type** (see [ADR-0012](../adr/0012-browser-python-notebooks.md)):

- **Supported cell types**: `markdown` (rendered through PolyMD's Markdown, KaTeX, Mermaid, and relative image pipeline with TOC extraction), `code` (syntax-highlighted with Pygments, preserving `execution_count` and pre-computed outputs), and `raw` (escaped `<pre>`).
- **Cell identity & metadata**: Existing non-empty `id` strings are preserved and deduplicated if repeated; missing IDs receive deterministic `cell-{index}` fallbacks. Standard Jupyter metadata flags `editable` and `deletable` (booleans, defaulting to `true`) are preserved.
- **Deterministic hash & size warning**: Raw `.ipynb` bytes are hashed with SHA-256 (`source_sha256`). Notebooks exceeding `5 MB` emit an `oversized_notebook` warning diagnostic.
- **Strict output sanitization**: Pre-computed `text/html` and `image/svg+xml` outputs are strictly sanitized server-side (and mirrored in the embedded non-executable `<script type="application/json" data-notebook-config>` payload). Forbidden elements (`<script>`, `<style>`, `<iframe>`, `<object>`, `<embed>`, `<applet>`, `<form>`, `<meta>`, `<base>`, `<link>`, `<foreignObject>`, and active SVG animation elements), inline `on*` event attributes, `srcdoc`, unsafe CSS (`url()`, `expression()`), external image URLs on HTML `<img>` / SVG `<image>` (only safe relative paths or `data:image/(png|jpeg|jpg|webp);base64,...` are permitted), non-local SVG `<use>` references (restricted to `#id` fragments), and `javascript:`/`vbscript:`/non-image `data:` URLs are stripped while preserving safe HTML tables, safe inline styles, safe vector SVG plots, and validated base64 raster images (`image/png`, `image/jpeg`, `image/webp`).
- **Downloads**: Original `.ipynb` attachments (`application/x-ipynb+json`) are served from `GET /c/{slug}/download/session/{session_id}/lab/notebook` and `GET /c/{slug}/download/session/{session_id}/solution` (when `solution` is `.ipynb`), strictly enforcing **Access Mode** and **Drip Content**. When `sessions[].lab` is an extended object with `instructions`, optional Markdown instructions and Lab Starter Kit downloads (`/lab/{download_ref}`) render above the notebook.
- **Course Search indexing**: `GET /api/c/{slug}/search` indexes plain text extracted from rendered `markdown` cells (and optional Markdown `instructions` plus declared lab `commands`) of unlocked `lab` and `solution` notebooks, deep-linking matches to `?tab=lab` or `?tab=solution`. Raw `code` cell source/outputs, `raw` cells, and Base64 image blobs are excluded from the search index. **Access Mode**, **Role**, and **Drip Content** are strictly enforced so locked notebooks never leak to `student` callers while `demo`, `teacher`, and `super-admin` bypass Drip per existing rules.
- **Offline read-only mode**: When `platform.python_runtime.mode` is `"disabled"` (the default), notebooks render read-only with a localized FR/EN notice, `.ipynb` download button, conditional Mermaid/KaTeX asset loading across Markdown cells, and zero external CDN requests.

---

## 4. `solution` — Official Solution Sheet

Same Markdown format as `lesson` (or a standard `.ipynb` **Python Notebook** as described above), independently controlled by Drip Content (`solution` content type) so instructors can reveal corrections after a session or lab. Rendered with a distinct crimson visual accent and downloadable as standalone `.md` (with embedded Base64 images) or original `.ipynb`.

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

### Quiz Parsing & Grading Rules

- Optional `## <Section Name>` headings group questions visually.
- Each question begins with `#### Question <N>: <Title>` (or `#### Question <N> : <Title>`).
- The prompt is the text between the heading and the first option line (a single outer `**...**` wrapper is stripped if present; internal bold spans such as `**first** and **second**` are preserved).
- Options match `- [ ] A) ...` or `- [x] B) ...` (`A`–`D`; uppercase letter).
- The correct answer is resolved from:
  - An explicit answer blockquote matching `> **Answer: X**` (EN) or `> **Réponse exacte : X**` (FR), OR
  - The single option marked with `[x]`.
  - If **both** an `[x]` option and an explicit answer blockquote are present and disagree, parsing records a `conflicting_answer` validation error (and raises `DocumentParseError` when `strict=True`).
- Optional explanation blockquote matches `> *Explanation:* ...` (EN) or `> *Explication pédagogique :* ...` (FR), supporting multi-line `>` continuation lines.
- Validation checks: valid frontmatter field types (`single_attempt` boolean, non-negative `max_score`, positive integer `bonus_from`), unique question numbers, at least 2 unique options per question, non-empty prompt text, exactly one valid correct answer matching an available option, no multiple `[x]` checkboxes, and no conflicting `[x]` vs explicit answer blockquotes.
- Empty quizzes (zero questions) emit a `no_questions_found` warning without failing strict parsing.
- Server-side grading (`grade_quiz`) compares trimmed, case-insensitive selections against parsed questions:
  - Regular questions satisfy `bonus_from is None or number < bonus_from`; bonus questions satisfy `bonus_from is not None and number >= bonus_from`.
  - `raw_points` counts all correctly answered questions (regular and bonus).
  - When `max_score` is set: `total = max_score` and `score = min(max_score, raw_points)`.
  - When `max_score` is `None`: `total` equals the count of regular (non-bonus) questions and `score = raw_points` (intentionally uncapped, so bonus points can produce `score > total` and `percentage > 100.0`).
  - `percentage = round((score / total) * 100, 2)` when `total > 0`, else `0.0`.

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
