# ADR-0012: Browser-Based Python Notebooks via Pyodide Web Worker and Opt-In Runtime

- **Status**: Accepted
- **Date**: 2026-12-31
- **Related**: [ADR-0002](0002-passwordless-public-and-course-scoped-auth.md), [ADR-0003](0003-precompiled-marp-slides-with-ci-workflows.md), [ADR-0005](0005-typed-markdown-documents-and-frontmatter.md), [ADR-0008](0008-declarative-course-theming-and-layout.md), [ADR-0011](0011-swiss-academic-studio-design-system.md)

## Context

Instructors want students to execute Python code directly inside the browser during hands-on labs without requiring local Python environments. At the same time, PolyMD enforces strong architectural invariants: zero server-side code execution risk, no user accounts ([ADR-0002](0002-passwordless-public-and-course-scoped-auth.md)), a lightweight Python-only Docker image ([ADR-0003](0003-precompiled-marp-slides-with-ci-workflows.md)), offline-first delivery with zero implicit external CDNs ([ADR-0005](0005-typed-markdown-documents-and-frontmatter.md)), declarative theming ([ADR-0008](0008-declarative-course-theming-and-layout.md)), and the zero-build-step *Swiss Academic Studio* UI ([ADR-0011](0011-swiss-academic-studio-design-system.md)).

## Decision

1. **Standard `.ipynb` (`nbformat` v4) inside existing `lab` and `solution` Content Types**: Do not introduce a 6th Content Type or alter the `drip_states` schema. `sessions[].lab` becomes polymorphic (`str` `.md`, `str` `.ipynb`, or `{ notebook, instructions?, packages?, files? }`, one primary notebook per Session in v1), and `sessions[].solution` also accepts `.ipynb`. Standard Jupyter cell metadata (`editable: false`, `deletable: false`) is respected so authors can protect setup, prompt, or self-check cells.
2. **Native *Swiss Academic Studio* UI + lazy-loaded Pyodide Web Worker**: Render Markdown cells through PolyMD's existing Markdown/KaTeX/Mermaid pipeline and Python code cells via a conditionally loaded, vendored CodeMirror 6 bundle (zero frontend build step, WCAG 2.1.2 `Escape` keyboard exit). Execute Python exclusively inside a browser Web Worker running Pyodide, initialized lazily on user action without requiring `COOP`/`COEP` response headers (infinite loops are interrupted by terminating and recreating the Worker).
3. **Opt-in `platform.python_runtime` distribution (`disabled` | `local` | `cdn`)**: Default to `disabled` so the Git repository, Python wheel, and base Docker image carry zero WASM binaries and make zero external CDN requests; notebooks gracefully degrade to a read-only view with `.ipynb` download. Operators explicitly opt into `local` (self-hosted directory served at `/runtime/pyodide/...` for air-gapped classrooms) or `cdn` (explicitly permitting browser fetches from a version-pinned Pyodide CDN or internal mirror, with explicit `allow_pypi: true|false` for `micropip` pure-Python wheels).
4. **100% client-side experimentation & IndexedDB persistence**: Avoid server-side execution, code submission endpoints, and new database tables in v1. Student edits and outputs persist in browser IndexedDB keyed by `(course_slug, session_id, notebook_role)` alongside the source `.ipynb` SHA-256 hash so Git sync updates trigger a non-destructive banner instead of overwriting student work, paired with client-side `.ipynb` export and reset controls.

## Considered Options

- **Embedded JupyterLite / Marimo WASM iframe**: Rejected because foreign UI chrome conflicts with *Swiss Academic Studio* theming, FR/EN i18n, and WCAG AA accessibility while adding heavier runtime overhead.
- **Custom executable Markdown dialect**: Rejected because it invents proprietary syntax, degrades authoring ergonomics in VS Code / JupyterLab / Colab, and requires conversion to export standard `.ipynb` files.
- **Vendoring Pyodide WASM in Git/wheel or defaulting to a public CDN**: Rejected because bundling adds 15–150+ MB to the repository/wheel and defaulting to a public CDN violates PolyMD's offline-first guarantee.
- **Server-side Jupyter or container execution**: Rejected due to severe RCE/sandboxing risk, operational complexity, and incompatibility with PolyMD's stateless lightweight runtime.
- **6th `notebook` Content Type**: Rejected because it unnecessarily expands the Drip Content matrix, Exam Mode preset, and session tab navigation.

## Consequences

- **Positive**: Safe zero-RCE execution in the browser; preserves the lightweight base image and offline-first default; cohesive visual, accessibility, and i18n experience; standard `.ipynb` authoring and export workflow.
- **Trade-offs**: Pyodide limits available packages to WASM-compiled Pyodide packages and pure-Python wheels (native C/C++/Rust extensions outside Pyodide, blocking `input()`, and `ipywidgets` are out of scope for v1); PolyMD maintains its own lightweight notebook cell renderer and strict rich-output sanitization pipeline.
