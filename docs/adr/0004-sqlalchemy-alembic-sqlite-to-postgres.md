# ADR-0004: SQLAlchemy 2.x + Alembic Persistence (SQLite Default, PostgreSQL-Ready)

- **Status**: Accepted
- **Date**: 2026-12-30

## Context

The legacy platform stored Drip Content in a single JSON file (`content_release.json`) and quiz results in a raw `sqlite3` database (`quiz_results.db`). In a multi-course platform with concurrent requests, JSON file locking breaks down, and future deployments may require PostgreSQL for high availability or shared backups.

## Decision

All mutable platform state is persisted via **SQLAlchemy 2.x** with schema migrations managed by **Alembic**, behind repository interfaces:

- Configured by a single environment variable: **`DATABASE_URL`**
  - Default: `sqlite:////app/data_persist/polymd.db` (zero external dependencies for self-hosters and local previews).
  - Production scale-up: `postgresql+psycopg://...` via the optional `polymd[postgres]` extra.
- Every table is strictly scoped by `course_slug`:
  - `quiz_submissions`: student attempts, normalized student key, server-computed score/total/percentage, JSON answers payload, IP, timestamp, with a partial/conditional unique index strategy compatible with both SQLite and PostgreSQL for single-attempt exams.
  - `drip_states`: per-course, per-session, per-content-type visibility flags (supporting JSON import/export for portability).
  - `course_sync_states`: last sync timestamp, active commit SHA, status (`ok`, `error`, `local`), and optional error message.
- Raw SQLite-specific SQL is forbidden in business logic and repositories.

## Consequences

- **Positive**: Zero-ops SQLite experience out of the box; atomic concurrency; clean, tested migration path to PostgreSQL without rewriting application code.
- **Negative**: Slightly more initial boilerplate (ORM models, repository classes, Alembic scripts) than raw `sqlite3`.
