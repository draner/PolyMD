---
title: "Lab 1: Tooling, Validation & Packaging"
commands:
  - label: "Validate this course in strict mode"
    command: "uv run polymd validate --strict ."
  - label: "Inspect sample metrics JSON"
    command: "uv run python -m json.tool labs/data/sample_metrics.json"
  - label: "Run the starter greeter script"
    command: "uv run python labs/starter_kit/src/greeter.py"
downloads:
  - label: "Starter Kit (ZIP)"
    path: "labs/starter_kit"
    archive: true
  - label: "Sample Metrics (JSON)"
    path: "labs/data/sample_metrics.json"
    archive: false
---

## Objectives

In this practical lab you will:

1. Download the starter kit archive and inspect its package structure.
2. Parse the sample metrics dataset (`sample_metrics.json`).
3. Verify the course repository with `polymd validate --strict`.

## Step-by-Step Instructions

### 1. Inspect the Starter Kit

Extract the downloaded **Starter Kit (ZIP)** and open `src/greeter.py`. Implement a clean greeting formatter returning `"Hello, <name>!"` with whitespace trimmed.

### 2. Analyze the Sample Dataset

Compute the mean score from `sample_metrics.json` and compare it against the cohort target threshold of `16.0 / 20.0`.

> [!TIP] Archive Exclusions
> When PolyMD zips a directory declared with `archive: true`, it automatically excludes `.venv`, `.git`, and `__pycache__`.
