# __POLYMD_TITLE__ (`__POLYMD_CODE__`)

This course repository was scaffolded with **PolyMD** (`--template full`).

## Repository Layout

All 8 standardized PolyMD document types are included out of the box:

- `course.yaml` — Course Manifest (metadata, `theme`, `layout`, sessions, resources, assessments).
- `lessons/01_intro.md` — Session lesson sheet (`lesson`).
- `slides/session_01.md` — Marp slide deck source (`slides`).
- `slides/session_01.html` — Minimal precompiled offline slide deck (rebuild with `polymd build-slides .` or CI).
- `labs/01_lab.md` — Practical lab with commands and downloadable files (`lab`).
- `labs/starter_note.txt` — Downloadable attachment referenced by `labs/01_lab.md`.
- `assessments/session_01_quiz.md` — Interactive formative quiz (`quiz`).
- `solutions/01_solution.md` — Official solution sheet (`solution`).
- `docs/cheatsheet.md` — Freeform resource page (`page`).
- `data/references/sample_item.md` — Searchable document collection item (`collection`).
- `assessments/rubric.md` — Project grading rubric (`page`).
- `assessments/peer_review.md` — Peer-review checklist (`page`).
- `assessments/final_exam.md` — Summative single-attempt final exam with bonus question (`quiz`).
- `evaluations/2026/README.md` — Cohort evaluation summary (`report`).
- `evaluations/2026/report_team_alpha.md` — Sample team evaluation report (`report`).
- `.forgejo/workflows/build-slides.yml` — Forgejo Actions workflow for Marp slides.
- `.github/workflows/build-slides.yml` — GitHub Actions workflow for Marp slides.

## Next Steps

1. Validate your course repository strictly:

   ```bash
   polymd validate --strict .
   ```

2. Compile Marp slides to full HTML and PDF locally (optional — CI workflows handle this on push):

   ```bash
   polymd build-slides .
   ```

   After generating `slides/session_01.pdf`, declare `pdf: "slides/session_01.pdf"` under `sessions[0].slides` in `course.yaml`.

3. Preview the course locally:

   ```bash
   polymd serve --course .
   ```
