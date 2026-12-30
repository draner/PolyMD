---
title: "PolyMD Authoring Cheatsheet"
description: "Quick reference for CLI commands, frontmatter keys, and Markdown conventions."
---

# PolyMD Authoring Cheatsheet

![PolyMD Architecture](../assets/architecture.svg)

## Essential CLI Commands

```bash
# Scaffold a bilingual course repository
polymd init my-course --lang en --title "My Course" --code "CS-101"

# Validate strictly (warnings fail with exit code 1)
polymd validate --strict my-course

# Preview a single local course without polymd.yaml
polymd serve --course my-course

# Compile Marp slide decks locally
polymd build-slides my-course --format all
```

## Supported Callout Alerts

Use GitHub-style blockquotes: `NOTE`, `TIP`, `IMPORTANT`, `WARNING`, and `CAUTION`.

## Course Access Modes

| Mode | Behavior |
| --- | --- |
| `public` | Open read access; student name requested only on quiz submission. |
| `password` | Requires `student_password_env` (plus optional `demo_password_env` and `teacher_password_env`). |
