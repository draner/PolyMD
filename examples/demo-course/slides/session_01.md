---
marp: true
theme: default
paginate: true
size: 16:9
header: "POLY-101 • Session 1"
footer: "PolyMD Open Teaching Lab"
---

<!-- _class: lead -->

# Architecture, Authoring & Schemas

![POLY-101 Slide Badge](images/badge.svg)

**Modern Python & Markdown Engineering (`POLY-101`)**

<!--
Welcome learners to Session 1 of POLY-101.
Introduce the goal: keeping every course asset readable as plain Git-tracked Markdown
while delivering a polished, offline-first web portal via PolyMD.
-->

---

## Why Git-Backed Courses?

- Every lesson stays readable in plain Markdown on any Git forge
- Pull requests review pedagogy, formulas, and code side by side
- Zero database lock-in for course content (only grades and drip state persist)
- Reproducible strict validation via `polymd validate --strict`

<!--
Emphasize portability: instructors own their course repositories independently of the platform.
Contrast with legacy LMS platforms where content is trapped inside opaque database exports.
-->

---

## The 8 Standardized Document Types

| Group | Document Types | Typical Location |
| --- | --- | --- |
| Session content | `lesson`, `slides`, `lab`, `quiz`, `solution` | `lessons/`, `slides/`, `labs/`, `assessments/`, `solutions/` |
| Resources | `page`, `collection` | `docs/`, `data/references/` |
| Assessments | `report` (plus `rubric`, `peer_review`, `final_exam`) | `evaluations/2026/`, `assessments/` |

<!--
Walk quickly through the three course areas: Sessions, Resources, and Assessments.
Point out that every document type is optional — courses enable only what they need.
-->

---

## Declaring a Course in `course.yaml`

```yaml
schema_version: "1"
code: "POLY-101"
language: "en"

theme:
  accent: "#0f4c81"

sessions:
  - id: "s1"
    title: "Architecture, Authoring & Schemas"
    lesson: "lessons/01_foundations.md"
    slides:
      source: "slides/session_01.md"
      html: "slides/session_01.html"
      pdf: "slides/session_01.pdf"
```

<!--
Highlight that course.yaml is validated with Pydantic v2 on load.
Point out the explicit html and pdf artifact paths so PolyMD serves precompiled slides
without running Node.js or Chromium on the server (ADR-0003).
-->

---

## Path Confinement & Security Rules

- All manifest paths, slide assets, and Markdown images stay **inside the course root**
- Symlinks escaping the course directory are rejected during validation and serving
- Credentials live strictly in environment variables referenced by `*_env` keys
- Summative quizzes deduplicate learners via **Normalized Student Key**

<!--
Remind authors why they should never commit .env files or tokens into a course repo.
Briefly demo how "Élodie Martin" and "martin elodie" normalize to the same key.
-->

---

## Session 1 Workflow & Next Steps

1. Run `uv run polymd validate --strict examples/demo-course`
2. Open the **Lab** tab and download the starter archive
3. Complete the **Session 1 Quiz** (formative, unlimited retries)
4. Inspect the **Solution** tab once ready to compare approaches

> **Tip:** Press `S` in the presenter window or open the dual-screen notes view to follow these cues live.

<!--
Wrap up Session 1 and give learners 2–3 minutes to switch to the Lab tab.
Encourage them to inspect the local badge.svg asset and Mermaid diagram in the Lesson tab.
-->
