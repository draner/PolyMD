---
title: "Solution 2: Quality Gate & Accessibility Checklist"
duration: "15m"
summary: "Verified checklist demonstrating how to keep course repositories accessible and CI-green."
---

# Solution 2 — Quality Gate & Accessibility Checklist

When preparing a course release:

1. Run `uv run polymd validate --strict .` and resolve every warning.
2. Confirm every image uses a relative path inside the course root and includes descriptive `alt` text.
3. Verify keyboard focus order across Session tabs, quiz radio groups, and download actions.
4. Keep both `.forgejo/workflows/build-slides.yml` and `.github/workflows/build-slides.yml` aligned with your Marp theme.
