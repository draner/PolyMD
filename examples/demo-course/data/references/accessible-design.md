---
id: "REF-03"
title: "Accessible & Bilingual Pedagogy"
category: "pedagogy"
tags: ["a11y", "i18n", "offline"]
summary: "Designing keyboard-navigable courses with FR/EN parity and accented search (e.g., pédagogie, séance)."
metadata:
  level: "Intermediate"
  reading_time: "6 min"
---

## Overview

Every PolyMD template follows semantic HTML landmarks, visible keyboard focus, WCAG AA contrast, and vendored offline assets. Full-text Collection search folds diacritics via NFKD normalization so queries like `pedagogie` or `seance` match `pédagogie` and `séance`.
