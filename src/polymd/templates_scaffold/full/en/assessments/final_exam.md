---
title: "Course Summative Final Exam"
single_attempt: true
max_score: 2
bonus_from: 3
---

## Part 1: Core Concepts

#### Question 1: Declarative Theming
**How are course visual styles customized in PolyMD `v0.2.0`?**
- [ ] A) By adding arbitrary `custom_css` files inside the course repository
- [x] B) Through validated `theme:` and `layout:` tokens inside `course.yaml`
- [ ] C) By overriding Jinja2 platform templates in `templates/`
- [ ] D) By linking external CDN stylesheets

> **Answer: B**
> *Explanation:* PolyMD enforces declarative, Pydantic-validated theme and layout tokens to preserve offline rendering, dark mode, and WCAG AA contrast.

#### Question 2: Quiz Authoring Syntax
**Which answer marker syntax works consistently across all UI Locales?**
- [x] A) `- [x]` checkboxes and canonical English `> **Answer: X**` / `> *Explanation:*` blockquotes
- [ ] B) Custom regexes translated into each new language
- [ ] C) HTML `<script>` blocks inside the Markdown file
- [ ] D) Inline comments inside `course.yaml`

> **Answer: A**
> *Explanation:* Quiz Markdown syntax is fixed and locale-independent so course repositories remain portable across UI Locales.

## Part 2: Bonus Challenge

#### Question 3: Strict Validation
**What does `polymd validate --strict .` do when a warning is reported?**
- [x] A) Exits with code `1` so CI catches warnings early
- [ ] B) Deletes the file that triggered the warning
- [ ] C) Ignores warnings and exits `0`
- [ ] D) Disables frontmatter parsing

> **Answer: A**
> *Explanation:* Strict mode promotes warnings (such as uncompiled slides or missing collection metadata) to failing checks with exit code `1`.
