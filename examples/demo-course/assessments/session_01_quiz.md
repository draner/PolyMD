---
title: "Session 1 Self-Check"
single_attempt: false
max_score: null
bonus_from: null
---

## Section A: Core Concepts

#### Question 1: Course Manifest File
**Which file declares a Course's metadata, Sessions, resources, and assessments?**
- [ ] A) `pyproject.toml`
- [x] B) `course.yaml`
- [ ] C) `polymd.lock`
- [ ] D) `README.txt`

> **Answer: B**
> *Explanation:* Every Course Source provides a `course.yaml` manifest at its root (or configured `subdir`).

#### Question 2: Secret Storage Hygiene
**How should private Git tokens and course passwords be configured in `polymd.yaml`?**
- [ ] A) Written directly as plaintext strings.
- [ ] B) Committed inside `course.yaml`.
- [x] C) Referenced by environment variable names (`*_env`).
- [ ] D) Stored in `slides/session_01.md`.

> **Answer: C**
> *Explanation:* Credentials are never committed to YAML files; PolyMD resolves `*_env` names from process environment variables at runtime.

#### Question 3: Precompiled Slide Artifacts
**Why does PolyMD serve precompiled Marp `.html` and `.pdf` artifacts instead of running Chromium inside the server?**
- [x] A) To keep the server container lean, fast, and Python-only.
- [ ] B) Because Markdown cannot contain headings.
- [ ] C) To require external CDN scripts at runtime.
- [ ] D) To disable PDF downloads.

> **Answer: A**
> *Explanation:* Compiling slides locally or in CI avoids bundling Node.js and headless Chromium in production containers.
