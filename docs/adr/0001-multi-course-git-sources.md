# ADR-0001: Multi-Course Hosting Backed by Git Sources

- **Status**: Accepted
- **Date**: 2026-12-30

## Context

The original teaching platform coupled the web server code directly to a single course repository. Reusing it for new courses meant duplicating the entire FastAPI application, templates, and deployment stack, making upgrades error-prone.

## Decision

PolyMD is a **multi-course Platform** whose **Course Sources** are declared declaratively in a single `polymd.yaml` file. Each Course lives in its own repository or directory and is served under `/c/{slug}`:

- **Git sources (`type: git`)**: Remote repositories (public or private) specifying `url`, `branch`, optional `subdir`, and environment-variable references for authentication (`token_env` or `ssh_key_env`). Secrets are never stored in `polymd.yaml` or committed to Git.
- **Local sources (`type: local`)**: Host filesystem `path:` for fast local authoring without pushing commits.
- **Synchronization triggers**:
  1. Initial clone/pull at Platform startup.
  2. Manual trigger from the admin console.
  3. Secured push webhook at `POST /api/webhooks/sync/{slug}` validated via `webhook_secret_env`.

Sync operations are tracked per `course_slug` in the database (**Sync State**).

## Consequences

- **Positive**: One running PolyMD instance serves many independent courses; platform upgrades automatically benefit every course; Infrastructure-as-Code friendly for Docker/Coolify deployments; zero secrets in version control.
- **Negative**: Requires a Git client in the runtime container and careful error handling when a remote repository is temporarily unreachable (the Platform must keep serving the last good checkout and record the error in Sync State).
- **Deferred**: Dynamic creation/editing of Course Sources through the admin UI is out of scope for v1.
