---
title: "Getting Started with PolyMD"
duration: "45m"
summary: "Overview of the course repository layout and Markdown authoring conventions."
---

# Getting Started with PolyMD

Welcome to this starter lesson written in standard Markdown.

> [!TIP]
> Everything stays readable directly on Forgejo, GitHub, and Obsidian.

## Learning Objectives

- [x] Understand how `course.yaml` declares sessions, resources, and assessments.
- [ ] Customize the declarative `theme` and `layout` blocks with WCAG AA colors.
- [ ] Keep precompiled slide decks and downloadable lab files under version control.

## Document Overview

| Document Type | Location | Purpose |
| --- | --- | --- |
| `lesson` | `lessons/01_intro.md` | Long-form study notes with TOC |
| `slides` | `slides/session_01.md` | Marp presentation deck and HTML output |
| `lab` | `labs/01_lab.md` | Hands-on instructions and downloads |
| `quiz` | `assessments/` | Server-graded formative and summative quizzes |
| `solution` | `solutions/01_solution.md` | Official corrections gated by Drip Content |
| `page` | `docs/`, `assessments/` | Cheatsheets, rubrics, and peer-review guides |
| `collection` | `data/references/` | Searchable and filterable Markdown catalog |
| `report` | `evaluations/2026/` | Ranked cohort evaluation reports |

## Example Code

```python
def greet(name: str) -> str:
    return f"Hello, {name}!"
```
