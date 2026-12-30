# PolyMD — Contributor & Agent Guide

PolyMD is an open-source, multi-course Markdown teaching platform powered by separate Git course repositories.

## Repository Layout

```text
PolyMD/
├── src/polymd/           # Python package source (src-layout)
├── tests/                # Pytest test suite
├── docs/
│   ├── architecture.md   # High-level architecture and routing map
│   ├── specs/            # User-facing configuration & document format specs
│   ├── adr/              # Architecture Decision Records
│   └── agents/           # Issue tracker, triage label, and domain doc rules
├── GLOSSARY.md           # Canonical single-context domain glossary
├── CHANGELOG.md          # Keep a Changelog history (SemVer)
├── README.md             # Project overview and quick start
└── pyproject.toml        # Packaging, dependencies, and tool config (uv)
```

## Documentation & Changelog Policy (Non-Negotiable)

PolyMD is an open-source project. **Code must never get ahead of user-facing documentation.**

- **Docs in the same change**: Every PR or commit that adds, modifies, or removes a feature, configuration key, CLI command, document format rule, or environment variable MUST update the corresponding documentation (`README.md`, `ROADMAP.md`, `docs/specs/*`, `docs/architecture.md`, and relevant ADRs) in the same change.
- **No undocumented behavior**: If a behavior is not documented, it is considered incomplete and fails review.
- **Consistent changelog**: Maintain `CHANGELOG.md` following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/). Every user-visible change MUST add a clear entry under `## [Unreleased]` (`Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, `Security`).

## Engineering Standards

- **Runtime & tooling**: Python 3.12+, managed with `uv`. Keep `uv run pytest`, `uv run ruff check src tests`, and `uv run mypy src` green before opening or merging a PR.
- **Configuration schemas**: Validate `polymd.yaml`, `course.yaml`, and document frontmatter with Pydantic v2 models matching `docs/specs/`.
- **Persistence**: Use SQLAlchemy 2.x + Alembic behind repository abstractions controlled by `DATABASE_URL`. Do not write SQLite-only raw SQL in business logic; keep compatibility with PostgreSQL. All persisted rows MUST be scoped by `course_slug`.
- **Security**: Never commit passwords, tokens, or secrets inside the repo or inside course repositories. Always reference credentials via environment variable names.
- **Offline-first & accessibility**: Do not introduce external runtime CDN dependencies (vendor frontend assets locally). Ensure semantic HTML, keyboard navigation, ARIA attributes, and accessible contrast ratios.
- **Internationalization**: Keep source code, technical docs, specs, and issue titles in English. Put every user-facing UI string behind the FR/EN i18n catalog.

## Agent skills

### Issue tracker

Issues and specs live on Forgejo (`git.renard.xyz`, repo `dranerv/PolyMD`) using the `fj` CLI (`forgejo-cli`). Forgejo is the canonical internal forge while GitHub (`draner/PolyMD`) is the unidirectional **Public Mirror** (see `docs/adr/0006-dual-forge-workflow-and-public-roadmap.md` and `docs/agents/issue-tracker.md`).

### Triage labels

Five canonical triage roles using default names (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout (`GLOSSARY.md` + `docs/adr/` at the repo root). See `docs/agents/domain.md`.
