# Modern Python & Markdown Engineering (`POLY-101`)

This repository is the official **PolyMD** demo course showcasing all 8 standardized Markdown document types plus interactive **Python Notebooks** (`.ipynb`, `nbformat` v4):

1. **`lesson`** — `lessons/01_foundations.md`, `lessons/02_quality_and_delivery.md` (callouts, Mermaid, KaTeX, code blocks, tables, task lists, local SVG images)
2. **`slides`** — `slides/session_01.{md,html,pdf}`, `slides/session_02.{md,html,pdf}` (Marp sources with precompiled offline HTML/PDF artifacts)
3. **`lab`** — `labs/01_tooling_lab.md` (classic Markdown lab with structured terminal `commands` + direct file and ZIP directory downloads) and Session 3 `labs/03_data_analysis.ipynb` (extended **Python Notebook** with `labs/03_data_analysis_instructions.md`, mounted CSV `labs/data/measurements.csv`, scientific Pyodide packages `numpy`/`matplotlib`, and pure-Python PyPI wheel `tabulate`)
4. **`solution`** — `solutions/01_tooling_solution.md`, `solutions/02_quality_solution.md`, and `solutions/03_data_analysis_solution.ipynb`
5. **`quiz`** — `assessments/session_01_quiz.md` (formative quiz) and `assessments/final_exam.md` (summative exam with `single_attempt`, `bonus_from`, and `max_score`)
6. **`page`** — `docs/cheatsheet.md`, `assessments/rubric.md`, `assessments/peer_review.md`
7. **`collection`** — `data/references/` (searchable catalog with multiple categories, tags, and accented terms)
8. **`report`** — `evaluations/2026/` (cohort summary and ranked team reports including a tied score)

## Validate & Preview Locally

```bash
uv run polymd validate --strict examples/demo-course
uv run polymd serve --course examples/demo-course
```

Then open `http://127.0.0.1:8000/c/demo-course` in your browser.
