---
title: "POLY-101 Summative Final Exam"
single_attempt: true
max_score: 4
bonus_from: 5
---

## Part 1: Core Engineering

#### Question 1: Normalized Student Key
**Which two student names map to the same Normalized Student Key?**
- [x] A) `"Élodie Martin"` and `"martin elodie"`
- [ ] B) `"Alice Martin"` and `"Bob Martin"`
- [ ] C) `"Jean Dupont"` and `"Jean Durand"`
- [ ] D) `"Sam Lee"` and `"Sam Li"`

> **Answer: A**
> *Explanation:* PolyMD strips accents, lowercases, replaces punctuation, and sorts tokens alphabetically so name order and casing match reliably.

#### Question 2: Path Confinement
**Which helper prevents relative paths and symlinks from escaping the trusted course root?**
- [ ] A) `os.system()`
- [x] B) `resolve_safe_path()`
- [ ] C) `yaml.unsafe_load()`
- [ ] D) `str.strip()`

> **Answer: B**
> *Explanation:* `resolve_safe_path()` resolves canonical paths and enforces `is_relative_to()` containment against the course root.

#### Question 3: Database Portability
**Which environment variable selects between SQLite and PostgreSQL backends?**
- [ ] A) `POLYMD_DB_DRIVER`
- [ ] B) `SQL_ENGINE_MODE`
- [x] C) `DATABASE_URL`
- [ ] D) `STORAGE_HOST`

> **Answer: C**
> *Explanation:* SQLAlchemy 2.x and Alembic read `DATABASE_URL`, supporting both SQLite and PostgreSQL transparently.

#### Question 4: Exam Mode Preset
**What does activating Exam Mode change in Drip Content?**
- [ ] A) Deletes all quiz submissions.
- [ ] B) Unlocks only `solution` files.
- [x] C) Unlocks only `quiz` content types and hides `lesson`, `slides`, `lab`, and `solution`.
- [ ] D) Disables authentication across all courses.

> **Answer: C**
> *Explanation:* Exam Mode lets instructors expose assessments cleanly while hiding lecture notes and solutions during an exam window.

## Part 2: Bonus Challenge

#### Question 5: Offline-First Rendering
**Why does PolyMD vendor Tailwind CSS, Alpine.js, Lucide, KaTeX, and Mermaid locally?**
- [x] A) So classrooms and air-gapped networks work reliably with zero external runtime CDNs.
- [ ] B) Because browsers prohibit CSS files served from the same origin.
- [ ] C) To prevent keyboard navigation from working.
- [ ] D) To disable print stylesheets.

> **Answer: A**
> *Explanation:* Vendoring all frontend assets guarantees deterministic, privacy-friendly, offline-safe rendering.
