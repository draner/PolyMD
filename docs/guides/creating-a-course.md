# Guide: Creating a Course

This guide walks through creating a PolyMD course from an empty directory to a
validated, platform-registered course. It is a **tutorial**: it shows the
commands and the conventions to follow, and links to the normative specs for
complete field references.

- [`../specs/course-yaml.md`](../specs/course-yaml.md) — `course.yaml` (Course Manifest) field reference.
- [`../specs/document-formats.md`](../specs/document-formats.md) — frontmatter and grammar for all 8 Document Types.
- [`../specs/polymd-yaml.md`](../specs/polymd-yaml.md) — `polymd.yaml` (Platform Config) field reference.
- [`../../GLOSSARY.md`](../../GLOSSARY.md) — canonical terms (Course, Session, Course Slug, Drip Content, …).

> [!NOTE]
> Terminology follows [`GLOSSARY.md`](../../GLOSSARY.md): the top-level unit is a
> **Course** (not a module or subject), its ordered units are **Sessions**
> (not chapters or weeks), and a Course is identified on the platform by its
> **Course Slug** from `polymd.yaml`.

---

## 1. Scaffold the course

```bash
polymd init my-course --template full --lang en --title "Intro to Python" --code "CS-101"
```

Options (all verified against `polymd init`):

| Option | Default | Effect |
|---|---|---|
| `--template` | `full` | Starter Template name. Only `full` exists; unknown names exit `1`. |
| `--lang` | `en` | Scaffold language: `en` or `fr`. Sets the manifest `language` and sample content. |
| `--title` | language-specific default | Written to `course.yaml` and `README.md`. |
| `--code` | `COURSE-101` | Short course code badge. |
| `--force` | off | Allow scaffolding into an existing non-empty directory. |

`polymd init` copies the Starter Template from
`src/polymd/templates_scaffold/full/{en,fr}/` and materializes `.gitignore`,
`.forgejo/workflows/build-slides.yml`, and `.github/workflows/build-slides.yml`.

**`polymd init` does not register the course.** It creates neither
`polymd.yaml` nor a Course Slug — see [§6. Registering in `polymd.yaml`](#6-registering-in-polymd-yaml).
For a zero-config preview of the scaffolded directory, use
`polymd serve --course my-course` (see [§7](#7-validate-and-preview)).

The freshly scaffolded course passes `polymd validate --strict` with
`0 error(s), 0 warning(s)`.

---

## 2. Course directory tree

A course is a plain Git repository (or local directory) whose root contains
`course.yaml`. The scaffolded `full` template produces:

```text
my-course/
├── course.yaml                  # Course Manifest (see §3)
├── README.md                    # Human-facing repo overview (not a Document Type)
├── .gitignore
├── .forgejo/workflows/build-slides.yml   # Marp CI (see §5)
├── .github/workflows/build-slides.yml
├── lessons/
│   └── 01_intro.md              # lesson
├── slides/
│   ├── session_01.md            # Marp source
│   └── session_01.html          # precompiled output
├── labs/
│   ├── 01_lab.md                # lab
│   └── starter_note.txt         # lab download target
├── assessments/
│   ├── session_01_quiz.md       # quiz
│   ├── rubric.md                # page (assessments.rubric)
│   ├── peer_review.md           # page (assessments.peer_review)
│   └── final_exam.md            # quiz (assessments.final_exam)
├── solutions/
│   └── 01_solution.md           # solution
├── docs/
│   └── cheatsheet.md            # page (resources.pages)
├── data/references/
│   └── sample_item.md           # collection item
└── evaluations/2026/
    ├── README.md                # report cohort summary
    └── report_team_alpha.md     # report (report_*.md)
```

### File conventions

These are **recommendations, not enforced rules** — `polymd validate` does not
check them. Follow them so courses stay predictable, but do not assume the
validator will catch a deviation.

- **Directory names** (`lessons/`, `slides/`, `labs/`, `assessments/`,
  `solutions/`, `docs/`, `data/`, `evaluations/`) come from the scaffold and
  the demo course. Any confined relative path works: `course.yaml` is the only
  source of truth for where a document lives.
- **Numbered prefixes** (`01_intro.md`, `02_quality_and_delivery.md`) order
  files *on disk*. Session order in the UI comes solely from the order of the
  `sessions:` list in `course.yaml`; collection and report order comes from
  alphabetical filename sorting inside their directory.
- **Session ids** (`s1`, `s2`, …) are URL-safe identifiers matching
  `^[a-z0-9_-]+$`, unique within the course. Slide files conventionally use
  `session_01.md` / `session_01.html` / `session_01.pdf` to match.
- **`assets/` is optional.** No directory is required for assets. Declare
  branding only when needed, e.g. `theme.logo: "assets/logo.svg"`; the path
  must stay inside the course root. The demo course uses `assets/` and
  `slides/images/`; the scaffold uses neither.
- **Undeclared files are ignored.** `polymd validate` only checks paths
  declared in `course.yaml` (plus `.md` files inside declared `collections`
  and `reports` directories). Orphan `.md` files are not validated and do not
  appear in the UI — declare every document you want published.

### Path rules (enforced)

Every path declared in `course.yaml` must be:

- a non-empty, **relative** path (no POSIX `/`, Windows drive, or UNC prefix),
- free of null bytes and `..` traversal segments,
- resolvable inside the course root (symlink escapes are rejected),
- written with `/` separators (backslashes are normalized to `/`).

---

## 3. `course.yaml`: the Course Manifest

`course.yaml` must sit at the course root (or at the `git.subdir` configured in
`polymd.yaml`). Full field reference:
[`../specs/course-yaml.md`](../specs/course-yaml.md).

### Required

| Field | Rule |
|---|---|
| `title` | Course display title. |
| `sessions[].id` | Unique, `^[a-z0-9_-]+$`. |
| `sessions[].title` | Session title. |

Everything else is optional, with these defaults: `schema_version: "1"`
(only version), `language: "en"` (`en` \| `fr`), `theme.accent: "#1e3a8a"`,
`defaults.first_session_open: true`, `defaults.unlock_all: false`.

### Sections

- **`theme`** — declarative visual tokens only (`accent`, `accent_dark`,
  `mode`, `logo`, `favicon`, `font`). Colors must be 6-digit hex and pass
  WCAG AA contrast (`>= 4.5:1`); `validate` warns, and `--strict` fails.
  Unknown `theme` keys are rejected (see [ADR-0008](../adr/0008-declarative-course-theming-and-layout.md)).
  No custom CSS, JavaScript, or Jinja2 overrides are allowed.
- **`layout`** — `sidebar_collapsed`, `show_toc`, `show_durations`,
  `default_tab`, `content_width`. Unknown keys (including the removed
  `layout.sessions_view`) are rejected.
- **`defaults`** — initial Drip Content state when no database state exists:
  `first_session_open` opens the first session's lesson, slides, lab, and
  quiz (solution stays locked); `unlock_all` opens everything.
- **`sessions[]`** — ordered list of Sessions. Each Session may declare any
  subset of `lesson`, `slides` (`{source, html, pdf}`), `lab` (a `.md` path,
  a standalone `.ipynb` **Python Notebook**, or `{notebook, instructions?,
  packages?, files?}`), `quiz`, and `solution` (`.md` or `.ipynb`) as confined
  relative paths. Undeclared content types are hidden from the UI.
- **`notebooks`** — optional course-level `packages: [...]` merged and
  deduplicated with each session's notebook `lab.packages`.
- **`resources`** — optional `pages[]` (`{id, title, file}`) and
  `collections[]` (`{id, title, dir}`). Page and collection ids are unique
  within their own list (the same id may be reused across the two lists).
- **`assessments`** — optional `rubric`, `peer_review`, `final_exam` (paths
  to `page` / `quiz` files) and `reports: {dir, title?}`.

> [!WARNING]
> **Strictness is not uniform.** Only `theme` and `layout` reject unknown
> keys. Other sections (top-level, `sessions[]`, `resources`, …) silently
> ignore unknown keys — a typo such as `lessons:` instead of `lesson:` will
> not fail validation, it will simply hide that content. Read `validate`
> output and diff your manifest against the spec when a document goes missing.

---

## 4. Sessions and document types

Sessions are Content Types rendered as tabs; resources and assessments use
the other Document Types. Frontmatter below is a **summary** — the normative
grammar for each type is in
[`../specs/document-formats.md`](../specs/document-formats.md).

All Markdown files are UTF-8 and may use optional YAML frontmatter
(`---` … `---`), GitHub alerts (`NOTE`, `TIP`, `IMPORTANT`, `WARNING`,
`CAUTION`), Mermaid, KaTeX, and relative images.

| Type | Where declared | Frontmatter (summary) |
|---|---|---|
| `lesson` | `sessions[].lesson` | `title?`, `duration?`, `summary?` |
| `slides` | `sessions[].slides.source` | Marp: `marp`, `theme`, `paginate`, `size`, `header`, `footer` |
| `lab` | `sessions[].lab` | `commands: [{label, command}]`, `downloads: [{label, path, archive?}]` |
| `solution` | `sessions[].solution` | Same as `lesson` |
| `quiz` | `sessions[].quiz`, `assessments.final_exam` | `title?`, `single_attempt`, `max_score`, `bonus_from`; body: `#### Question N: …`, `- [ ] A)…` / `- [x] B)…`, `> **Answer: X**` (EN) or `> **Réponse exacte : X**` (FR) |
| `page` | `resources.pages[].file`, `assessments.rubric`, `assessments.peer_review` | `title?`, `description?` |
| `collection` | `resources.collections[].dir` | Per file: `id`, `title` (required), `category?`, `tags?`, `summary?`, `metadata?`; `README.md` and subdirectories are skipped |
| `report` | `assessments.reports.dir` | Directory with `README.md` (`cohort`, `date`, `max_score`, `criteria[]`, …) plus `report_*.md` files (`id`, `name`, `members`, `scores{}`, …) |

Quiz specifics worth getting right the first time:

- Mark exactly one correct option per question, either with `[x]` or with an
  explicit answer blockquote — if both are present and disagree, validation
  fails (`conflicting_answer`). FR/EN answer and explanation markers are both
  accepted regardless of `language`.
- Question numbers must be unique and each question needs at least 2 options.

To see all 8 types together in a richer example than the 1-session scaffold,
study [`examples/demo-course/`](../../examples/demo-course/) — three sessions,
precompiled HTML **and** PDF slides, `assets/`, a lab starter kit, a cohort
report with tied scores, and **Session 3 (`s3`)** showcasing an extended
**Python Notebook** `lab` (`instructions`, mounted CSV dataset, `numpy`,
`matplotlib`, and pure-Python PyPI wheel `tabulate`) with a matching `.ipynb`
`solution`. It passes `polymd validate --strict` cleanly.

### Authoring a Python Notebook Lab

You can attach standard Jupyter Notebooks (`.ipynb`, `nbformat` v4) to
`sessions[].lab` and `sessions[].solution` without introducing a 6th Content
Type ([ADR-0012](../adr/0012-browser-python-notebooks.md)):

```yaml
notebooks:
  packages: ["numpy"] # Optional course-wide defaults

sessions:
  - id: "s3"
    title: "Interactive Data Analysis"
    lab:
      notebook: "labs/03_data_analysis.ipynb"
      instructions: "labs/03_data_analysis_instructions.md" # Optional Markdown sheet + downloads
      packages: ["matplotlib", "tabulate"]                 # Merged after notebooks.packages
      files: ["labs/data/measurements.csv"]                # Mounted in the Pyodide Worker VFS
    solution: "solutions/03_data_analysis_solution.ipynb"
```

- **Protected cells**: Set `"editable": false` and/or `"deletable": false` in
  standard Jupyter cell `metadata` to lock setup, prompt, or self-check cells.
- **Keep notebooks lightweight**: Clear large cached outputs before committing
  (`polymd validate` warns above `5 MB` and fails under `--strict`).
- **Execution modes**: By default `platform.python_runtime.mode` is `"disabled"`
  (offline read-only view + `.ipynb` download). For interactive execution,
  either opt into `"cdn"` (optionally setting `allow_pypi: true` for
  pure-Python wheels like `tabulate`) or set up an air-gapped `"local"` Pyodide
  directory as documented in
  [`../specs/polymd-yaml.md#self-hosted-python-runtime-provisioning-mode-local`](../specs/polymd-yaml.md#self-hosted-python-runtime-provisioning-mode-local).

---

## 5. Slides workflow

Slides are **precompiled Marp decks** served directly by the Python-only
runtime — no Node.js or Chromium at serve time
([ADR-0003](../adr/0003-precompiled-marp-slides-with-ci-workflows.md)).

1. Write the Marp source, e.g. `slides/session_01.md`.
2. Compile locally (needs `marp` on `PATH`, or falls back to
   `npx --yes @marp-team/marp-cli`):

   ```bash
   polymd build-slides my-course
   polymd build-slides my-course --format html --session s1   # all|html|pdf, all|s<id>
   ```

   Outputs go to the declared `slides.html` / `slides.pdf` paths (or alongside
   the source when omitted).
3. Commit the compiled `.html` (and `.pdf`, if declared) alongside the source.
   The scaffolded CI workflows (`.forgejo/workflows/build-slides.yml`,
   `.github/workflows/build-slides.yml`) rebuild them on push.

`polymd validate` warns (`uncompiled_slides`) when a source has no compiled
HTML/PDF and errors if any declared slide path is missing on disk. Speaker
notes (`<!-- … -->`) are teacher-only and stripped from student-facing views.

---

## 6. Registering in `polymd.yaml`

A scaffolded course becomes visible on the platform only after you register it
in the Platform Config. Start from the annotated example:

```bash
cp polymd.yaml.example polymd.yaml
```

Then add an entry under `courses:`. The **slug is yours to choose**: unique,
matching `^[a-z0-9]+(?:-[a-z0-9]+)*$`. `polymd init` does not generate one.

```yaml
courses:
  - slug: "my-course"
    source:
      type: "local"          # or "git" (see below)
      path: "../my-course"   # relative to polymd.yaml
    listed: true
    access:
      mode: "public"
```

- **`type: "local"`** — point `path` at the scaffolded directory (resolved
  relative to `polymd.yaml`). Use this while authoring.
- **`type: "git"`** — `url`, `branch` (default `main`), optional `subdir`
  (must stay inside the repo) containing `course.yaml`. Private repos use
  `token_env` **or** `ssh_key_env` (never both). PolyMD clones shallowly into
  `<data_dir>/courses/<slug>` and syncs on startup and via webhooks.
- **`listed: false`** hides the course from the catalog (`/`) while keeping
  its direct URL `/c/{slug}` working.
- **`access.mode: "password"`** requires `student_password_env`;
  `demo_password_env` / `teacher_password_env` are optional in both modes.

> [!IMPORTANT]
> **Secrets only via `*_env` names.** Never write a password, Git token, SSH
> key path, or webhook secret value into `polymd.yaml`; reference the
> environment variable that holds it. Full field reference:
> [`../specs/polymd-yaml.md`](../specs/polymd-yaml.md).

---

## 7. Validate and preview

```bash
polymd validate my-course            # 0 = valid (warnings OK), 1 = errors
polymd validate --strict my-course   # warnings also fail
polymd validate polymd.yaml          # platform config; local courses validated recursively
polymd serve --config polymd.yaml    # multi-course
polymd serve --course my-course      # single-course local preview, no polymd.yaml needed
```

`polymd serve --course` derives a throwaway slug from the directory name and
uses a local SQLite database under `<dir>/.polymd/`; it does not register the
course on any platform.

### Troubleshooting

- **"Undeclared document is invisible"** — the file is not referenced from
  `course.yaml` (or a typo'd key was silently ignored; see §3). Orphan
  `.md` files are not validated.
- **`missing_slide_html` / `missing_slide_pdf`** — compile with
  `polymd build-slides` or remove the unbuilt path from the manifest.
- **`uncompiled_slides` (warning)** — source exists but no compiled output.
  Run `build-slides` before publishing; it fails under `--strict`.
- **`low_contrast_accent`** — `theme.accent` / `accent_dark` is below WCAG AA
  `4.5:1`; `validate` suggests a replacement hex.
- **`path_traversal`** — a declared path is absolute, contains `..`, or a
  symlink escapes the course root. Fix the path; do not work around it.
- **`conflicting_answer`** — a quiz question's `[x]` option disagrees with
  its `> **Answer: X**` blockquote. Make them agree (or keep only one).
- **`invalid_notebook` / `missing_notebook_file`** — a referenced `.ipynb`
  file is not valid UTF-8 `nbformat` v4 JSON (check `cells`, `cell_type`, and
  `source`), or an entry in `sessions[].lab.files[]` does not exist.
- **`oversized_notebook` (warning)** — a `.ipynb` exceeds `5 MB`; clear heavy
  cell outputs before committing or move datasets to external files (fails
  under `--strict`).
- **`missing_python_runtime_dir`** — `platform.python_runtime.mode: "local"`
  points to a missing path or a file instead of an extracted Pyodide directory.
  Populate `local_dir` from an official version-pinned `pyodide-*.tar.bz2`
  release archive (and optional `wheels/` + `wheels/index.json` for extra
  pure-Python packages) as documented in
  [`../specs/polymd-yaml.md`](../specs/polymd-yaml.md#self-hosted-python-runtime-provisioning-mode-local).
- **Course missing from the platform** — it is not registered in
  `polymd.yaml`, or a `git` source has not synced yet. Check
  `polymd validate polymd.yaml` and the admin Sync State.
