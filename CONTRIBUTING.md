# Contributing to PolyMD

Thank you for your interest in contributing to **PolyMD**!

- **Bug reports & feature requests**: [GitHub Issues](https://github.com/draner/PolyMD/issues)
- **Questions, ideas & announcements**: [GitHub Discussions](https://github.com/draner/PolyMD/discussions)
- **Upcoming milestones**: [`ROADMAP.md`](ROADMAP.md)

## How Contributions Work (Public Mirror Model)

PolyMD is developed on a private primary forge and published to GitHub (`https://github.com/draner/PolyMD`) via a unidirectional **Public Mirror** (`main` and `v*` release tags only). See [ADR-0006](docs/adr/0006-dual-forge-workflow-and-public-roadmap.md) for the rationale.

- You are welcome to open **issues**, start **discussions**, and submit **pull requests** on GitHub.
- Maintainers do **not** click GitHub's *Merge* button directly, because `main` stays strictly fast-forwarded from the primary forge. Accepted pull requests are integrated on the primary forge (preserving your Git authorship/attribution) and published back to GitHub automatically.
- Accepted bug reports and feature requests are tracked internally until the fix or feature ships in a release, at which point the GitHub issue is closed with a link to the release or commit.

## Local Development Setup

PolyMD requires **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/draner/PolyMD.git
cd PolyMD
uv sync
```

Before opening a pull request, make sure all quality gates pass:

```bash
uv run pytest
uv run ruff check src tests
uv run mypy src
```

## Non-Negotiable Project Standards

PolyMD enforces a strict documentation-first policy: **code must never get ahead of user-facing documentation**.

- **Docs in the same change**: Every change that adds, modifies, or removes a feature, configuration key, CLI command, document format rule, or environment variable must update the corresponding documentation (`README.md`, `ROADMAP.md`, `docs/specs/*`, `docs/architecture.md`, and relevant ADRs) in the same change.
- **Changelog entry**: Maintain [`CHANGELOG.md`](CHANGELOG.md) following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/). Add a clear entry under `## [Unreleased]` (`Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, or `Security`) for every user-visible change.
- **Configuration schemas**: Validate `polymd.yaml`, `course.yaml`, and document frontmatter with Pydantic v2 models matching `docs/specs/`.
- **Persistence**: Use SQLAlchemy 2.x + Alembic behind repository abstractions controlled by `DATABASE_URL`. Keep compatibility with both SQLite and PostgreSQL (no SQLite-only raw SQL in business logic). All persisted rows must be scoped by `course_slug`.
- **Security**: Never commit passwords, tokens, or secrets in code, tests, docs, or example configs. Always reference credentials via environment variable names.
- **Offline-first & accessibility**: Do not introduce external runtime CDN dependencies (vendor frontend assets locally). Ensure semantic HTML, keyboard navigation, ARIA attributes, and accessible contrast ratios.
- **Internationalization**: Keep source code, technical documentation, specs, and issue titles in **English**. Place every user-facing UI string behind the FR/EN i18n catalog.

## Code Style & Commit Guidance

- Keep changes focused and minimal; avoid unrelated refactors.
- Use clear commit messages (Conventional Commits style such as `feat(config): ...`, `fix(web): ...`, `docs(...): ...`).
- Use canonical domain terminology from [`GLOSSARY.md`](GLOSSARY.md).

## License

By contributing to PolyMD, you agree that your contributions will be licensed under the [MIT License](LICENSE).
