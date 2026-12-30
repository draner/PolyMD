---
title: "Session 1 Self-Check"
single_attempt: false
---

## Core Concepts

#### Question 1: Course Manifest File
**Which file defines a PolyMD course's metadata and sessions?**
- [ ] A) `polymd.yaml`
- [x] B) `course.yaml`
- [ ] C) `syllabus.json`
- [ ] D) `README.md`

> **Answer: B**
> *Explanation:* Each course repository provides a `course.yaml` manifest describing its metadata, language, theme, layout, sessions, resources, assessments, and defaults.

#### Question 2: Precompiled Slides
**Where are Marp slide decks recommended to be compiled?**
- [ ] A) Inside the browser at runtime
- [x] B) In CI workflows (Forgejo/GitHub Actions) or locally via `polymd build-slides`
- [ ] C) Inside the SQLite database
- [ ] D) They cannot be compiled to PDF

> **Answer: B**
> *Explanation:* Precompiling slides keeps the PolyMD runtime container lightweight without Node.js or headless Chromium.
