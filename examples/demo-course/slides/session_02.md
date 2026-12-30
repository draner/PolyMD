---
marp: true
theme: default
paginate: true
size: 16:9
header: "POLY-101 • Session 2"
footer: "PolyMD Open Teaching Lab"
---

# Testing, Accessibility & Delivery

**Modern Python & Markdown Engineering (`POLY-101`)**

---

## Automated Quality Gates

- `uv run ruff check src tests`
- `uv run mypy src`
- `uv run pytest`
- `uv run polymd validate --strict examples/demo-course`

---

## Offline-First Delivery

- Zero external runtime CDN dependencies
- Vendored Tailwind, Alpine.js, Lucide, KaTeX, and Mermaid
- Precompiled Marp `.html` and `.pdf` decks built in CI
