---
title: "Lab 3: Cohort Metrics with Python Notebooks"
commands:
  - label: "Validate this course in strict mode"
    command: "uv run polymd validate --strict ."
  - label: "Preview measurements dataset"
    command: "uv run python -c \"import pathlib; print(pathlib.Path('labs/data/measurements.csv').read_text())\""
downloads:
  - label: "Cohort Measurements (CSV)"
    path: "labs/data/measurements.csv"
    archive: false
---

## Objectives

In this interactive **Python Notebook** lab you will:

1. Load the mounted `labs/data/measurements.csv` dataset directly inside the browser-based Pyodide runtime.
2. Compute summary statistics with `numpy` and format a Markdown report table using `tabulate` (a pure-Python PyPI wheel).
3. Visualize team performance across sessions with `matplotlib`.

> [!NOTE] Offline Read-Only Mode
> When `platform.python_runtime.mode` is `"disabled"` (the default), this notebook remains readable with full syntax highlighting and `.ipynb` download support without making external CDN requests. Enable `mode: "local"` (air-gapped) or `mode: "cdn"` (with `allow_pypi: true` for `tabulate`) to run cells interactively in your browser.
