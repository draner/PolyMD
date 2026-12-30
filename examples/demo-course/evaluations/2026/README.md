---
cohort: "Cohort 2026"
date: "2026-12-15"
max_score: 20
criteria:
  - key: "c1"
    label: "Architecture & CI"
    max: 5
  - key: "c2"
    label: "Implementation"
    max: 10
  - key: "c3"
    label: "Tests & Docs"
    max: 5
bonus_label: "Bonus"
bonus_max: 2
checks:
  - "polymd validate --strict: passed (0 errors, 0 warnings)"
  - "pytest: all integration checks green"
  - "accessibility: keyboard navigation verified"
---

## Cohort Observations

All three teams delivered clean, self-contained Markdown courses following the PolyMD specification. **Team Alpha** and **Team Beta** tied for **rank 1** with `18.0 / 20`, demonstrating competition ranking (`1, 1, 3`).
