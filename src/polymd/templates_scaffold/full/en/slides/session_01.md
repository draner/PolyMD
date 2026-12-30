---
marp: true
theme: default
paginate: true
size: 16:9
header: "Session 1"
footer: "Powered by PolyMD"
---

<!-- _class: lead -->

# Getting Started with PolyMD

**Session 1 — Starter Marp Slide Deck**

<!--
Welcome to your newly scaffolded PolyMD course.
Edit slides/session_01.md and recompile with `polymd build-slides` or push to trigger CI.
-->

---

## Course Repository Structure

- `course.yaml` declares sessions, resources, assessments, theme, and layout
- `lessons/` holds long-form study sheets with automatic Table of Contents
- `slides/` stores Marp Markdown sources and precompiled HTML/PDF decks
- `labs/`, `solutions/`, `docs/`, `data/`, and `evaluations/` complete the 8 types

<!--
Briefly orient students or co-authors around the repository layout.
Every directory stays browsable directly on Forgejo or GitHub.
-->

---

## The 8 PolyMD Document Types

| Area | Document Types |
| --- | --- |
| Session | `lesson`, `slides`, `lab`, `quiz`, `solution` |
| Resources | `page`, `collection` |
| Assessments | `report` (plus `rubric`, `peer_review`, `final_exam`) |

<!--
Point out that unused document types can simply be removed from course.yaml.
This starter template includes all 8 so you can explore every feature right away.
-->

---

## Validating Your Manifest

```yaml
schema_version: "1"
language: "en"
theme:
  accent: "#1e3a8a"
  accent_dark: "#93c5fd"
  mode: "auto"
  font: "editorial"
```

- Both light and dark accent colors are verified for **WCAG AA contrast** (`>= 4.5:1`)
- Run `polymd validate --strict .` before every push

<!--
Explain how declarative theming works without custom CSS (ADR-0008).
Strict validation catches broken links, missing assets, and low-contrast colors early.
-->

---

## Compiling Slides Locally or in CI

```bash
# Validate everything strictly
polymd validate --strict .

# Rebuild Marp HTML & PDF outputs locally
polymd build-slides .

# Preview your course locally in the browser
polymd serve --course .
```

- Bundled workflows compile slides automatically on **Forgejo Actions** and **GitHub Actions**

<!--
Remind authors that precompiled slides keep the PolyMD runtime container lightweight
and Python-only with zero Node.js runtime dependency (ADR-0003).
-->

---

## Next Steps

1. Update `title`, `code`, and `organization` in `course.yaml`
2. Customize this deck and `lessons/01_intro.md`
3. Add quiz questions in `assessments/session_01_quiz.md`
4. Push to your Git repository and connect it in `polymd.yaml`

<!--
Close Session 1 by inviting participants to run `polymd serve --course .` and test
the Lesson, Slides, Lab, Quiz, and Assessments tabs locally.
-->
