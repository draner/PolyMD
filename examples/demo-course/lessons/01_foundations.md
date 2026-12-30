---
title: "Architecture, Authoring & Schemas"
duration: "2h"
summary: "How PolyMD structures Git-backed teaching repositories with validated schemas and rich offline Markdown."
---

# Session 1 — Architecture, Authoring & Schemas

Welcome to **POLY-101**. Every lesson in PolyMD stays readable as plain Markdown on Forgejo, GitHub, or Obsidian while unlocking interactive rendering inside the web platform.

> [!NOTE] Offline-First Teaching
> All diagrams, formulas, syntax highlighting, and interactive controls run locally with zero external CDN dependencies.

> [!TIP] Validate Early
> Run `uv run polymd validate --strict .` before pushing a commit so typos in `course.yaml` or quiz answers are caught immediately.

> [!IMPORTANT] Course Root Confinement
> Every relative path in `course.yaml`, lab downloads, and Markdown image links must stay strictly inside the course directory.

> [!WARNING] Never Commit Secrets
> Reference tokens and passwords only via `*_env` names inside `polymd.yaml` — never inside a course repository.

> [!CAUTION] Single-Attempt Exams
> Summative quizzes marked `single_attempt: true` deduplicate learners by Normalized Student Key (`"Élodie Martin"` matches `"martin elodie"`).

## Platform Architecture

![PolyMD Architecture](../assets/architecture.svg)

```mermaid
flowchart LR
    Repo["Git Course Repo"] --> Sync["CourseSyncService"]
    Sync --> Parser["Markdown Parsers (8 Types)"]
    Parser --> Web["FastAPI + Offline UI"]
    Web --> DB[("SQLite / PostgreSQL")]
```

## Quantitative Scoring Model

When a summative exam includes bonus questions alongside a score cap $M$, PolyMD computes the final score $S$ from the raw count of correct answers $R$:

$$
S = \min(M, R), \qquad P = \frac{S}{M} \times 100
$$

Without a cap, bonus points may lift $P$ above $100\%$, making extra challenges rewarding for advanced learners.

## Validating a Manifest in Python

```python
from pathlib import Path
from polymd.config import load_course_manifest

manifest = load_course_manifest(Path("examples/demo-course"))
print(f"{manifest.code}: {manifest.title} ({len(manifest.sessions)} sessions)")
```

## Document Type Overview

| Document Type | Purpose | Typical Location |
| --- | --- | --- |
| `lesson` | Long-form reading notes with TOC | `lessons/*.md` |
| `slides` | Marp decks with precompiled HTML/PDF | `slides/*.{md,html,pdf}` |
| `lab` | Hands-on instructions + downloads | `labs/*.md` |
| `solution` | Official correction gated by Drip Content | `solutions/*.md` |
| `quiz` | Server-graded MCQ or final exam | `assessments/*.md` |
| `page` | Freeform guide, rubric, or protocol | `docs/*.md` |
| `collection` | Searchable YAML-indexed catalog | `data/references/*.md` |
| `report` | Ranked Cohort Report cards | `evaluations/2026/` |

## Session Checklist

- [x] Read the course architecture diagram
- [x] Inspect the scoring formula
- [ ] Review the Marp slide deck
- [ ] Complete the tooling lab and formative quiz
