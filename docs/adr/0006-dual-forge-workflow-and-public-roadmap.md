# ADR-0006: Dual-Forge Workflow and Public Roadmap

- **Status**: Accepted
- **Date**: 2026-12-30

## Context

PolyMD is developed privately on a self-hosted Forgejo server (`https://git.renard.xyz/dranerv/PolyMD`) while being published as an open-source project on GitHub (`https://github.com/draner/PolyMD`). We need a clear workflow that keeps active development branches, internal pull requests, and agent-driven backlog management private on Forgejo, while giving external users a transparent, low-noise view of project milestones, releases, and ways to participate on GitHub.

Note on terminology: `GLOSSARY.md` reserves **Sync State** for synchronizing *Course* repositories inside the PolyMD product. To avoid semantic collision, this document uses **Public Mirror** for Forgejo → GitHub replication.

## Decision

PolyMD uses a **single Git tree with a unidirectional Public Mirror**:

1. **Forgejo as sole write source of truth**: All development branches (`feat/*`, `wip/*`, etc.), internal pull requests, technical issues, and agent workflows live exclusively on Forgejo (`origin`: `https://git.renard.xyz/dranerv/PolyMD`).
2. **Selective Public Mirror to GitHub**: A Forgejo Actions workflow (`.forgejo/workflows/mirror-github.yml`) pushes **only `main` and `refs/tags/v*`** to GitHub (`github`: `https://github.com/draner/PolyMD`), without `--force`, serialized with `concurrency`, and runnable manually via `workflow_dispatch`. It authenticates with a Fine-grained GitHub PAT stored in the Forgejo Actions secret `MIRROR_GITHUB_TOKEN` (requiring `Contents: Read and write` and `Workflows: Read and write`) and targets the repository configured in the `MIRROR_GITHUB_REPO` variable (defaulting to `draner/PolyMD`; the `MIRROR_GITHUB_*` prefix is used because Forgejo disallows the reserved `GITHUB_` prefix on Actions secrets and variables).
3. **Public milestones and releases**:
   - `ROADMAP.md` (in English) is the single versioned source of truth for product milestones (organized by SemVer target without referencing internal Forgejo `#N` issue numbers).
   - `CHANGELOG.md` continues to follow Keep a Changelog under `## [Unreleased]`.
   - `.github/workflows/release.yml` runs on mirrored `v*` tags using the native `GITHUB_TOKEN`, extracts the matching section from `CHANGELOG.md`, and creates or updates a GitHub Release (automatically flagging `-alpha`, `-beta`, and `-rc` tags as pre-releases).
   - Major milestones are announced in **GitHub Discussions** (`Announcements`). We do not duplicate GitHub Milestones alongside `ROADMAP.md`.
4. **Community facade and anti-divergence rule**:
   - GitHub Issues (structured via `.github/ISSUE_TEMPLATE/`) and Discussions remain open for bug reports, feature proposals, and questions.
   - **Never merge a pull request directly in the GitHub UI.** Doing so diverges `main` between GitHub and Forgejo and breaks the non-forced mirror push. External PRs are fetched locally (`git fetch github pull/<id>/head:pr-github-<id>`), reviewed and tested, merged on Forgejo, and published back via the Public Mirror.
   - Retained GitHub Issues are copied into the Forgejo backlog with `Upstream: github#<id>` at the top of the issue body, and closed on GitHub once released.
5. **Identical repository tree on both forges**: User-facing docs (`README.md`, `ROADMAP.md`, `CONTRIBUTING.md`) target GitHub and public readers. `AGENTS.md` and `docs/agents/` remain committed as maintainer workflow documentation (containing zero secrets).

## Considered Options

- **Forgejo native Push Mirror**: Rejected because it invokes `git push --mirror`, which exposes private working branches (`feat/*`, `wip/*`) and non-release refs on GitHub.
- **Bidirectional Git mirroring**: Rejected because concurrent writes on Forgejo and GitHub create split-brain histories and fragile conflict resolution.
- **Automated issue/milestone sync from Forgejo to GitHub**: Rejected because internal backlog issues (including agent tasks and implementation slices) are noisy for end users and two-way issue mapping is brittle to maintain.
- **Stripping `docs/agents/` or rewriting history for GitHub**: Rejected because maintaining divergent Git trees breaks commit SHAs and complicates verification.

## Consequences

- **Positive**: Private iteration pace stays isolated on Forgejo; GitHub presents a clean `main` branch, semantic releases, and a readable roadmap; zero divergence risk as long as the no-direct-merge rule is followed.
- **Negative**: Contributors cannot see real-time internal branch progress or be merged directly via the GitHub UI button; maintainers must keep `MIRROR_GITHUB_TOKEN` rotated before expiration and include `Workflows: Read and write` permission.
- **Recommended hardening**: Enable branch protection or a ruleset on GitHub `main` so accidental direct merges or pushes in the GitHub UI are blocked.
