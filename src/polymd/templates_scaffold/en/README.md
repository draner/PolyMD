# __POLYMD_TITLE__ (`__POLYMD_CODE__`)

This course repository was scaffolded with **PolyMD**.

## Repository Layout

- `course.yaml` — Course Manifest (metadata, sessions, resources, theme).
- `lessons/01_intro.md` — Session lesson sheet (`lesson`).
- `slides/session_01.md` — Marp slide deck source (`slides`).
- `labs/01_lab.md` — Practical lab with commands and downloadable files (`lab`).
- `assessments/session_01_quiz.md` — Interactive formative quiz (`quiz`).
- `solutions/01_solution.md` — Official solution sheet (`solution`).
- `docs/cheatsheet.md` — Freeform resource page (`page`).
- `data/references/` — Searchable document collection (`collection`).
- `.forgejo/workflows/build-slides.yml` — Forgejo Actions workflow for Marp slides.
- `.github/workflows/build-slides.yml` — GitHub Actions workflow for Marp slides.

## Next Steps

1. Validate your course repository:

   ```bash
   polymd validate .
   ```

2. Compile Marp slides locally (optional — CI workflows handle this on push):

   ```bash
   polymd build-slides .
   ```

   After generating `slides/session_01.html` and `slides/session_01.pdf`, declare them under `sessions[0].slides` in `course.yaml`.

3. Preview the course locally:

   ```bash
   polymd serve --course .
   ```
