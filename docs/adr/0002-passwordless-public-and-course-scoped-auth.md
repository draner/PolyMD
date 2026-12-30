# ADR-0002: Zero-Registration Auth with Super-Admin and Course-Scoped Access Modes

- **Status**: Accepted
- **Date**: 2026-12-30

## Context

In university lectures and workshops, requiring students to create accounts, verify emails, or remember credentials introduces heavy friction and privacy overhead. At the same time, instructors need to restrict unpublished materials, protect internal courses, and share open courses freely.

## Decision

PolyMD adopts a **zero-registration authentication model** with no persistent user account table:

- **Listing Visibility**: Each course in `polymd.yaml` declares `listed: true | false`. Listed courses appear on `/`; unlisted courses remain reachable only at `/c/{slug}`.
- **Platform Super-Admin**: Authenticated via `POLYMD_ADMIN_KEY` with full access to all courses, Git sync controls, and global admin views.
- **Per-course Access Mode**:
  - `public`: Open read access with no password prompt. A student's full name is requested only when submitting a quiz.
  - `password`: Access requires a password referenced via environment variables (`student_password_env`, optional `demo_password_env`, optional `teacher_password_env`). Secrets never live in course repositories.
- **Roles**: `super-admin`, `teacher` (course-scoped), `demo` (read-only bypass of Drip Content locks), and `student` (subject to Drip Content).
- **Security controls**: HMAC-SHA256 signed `HttpOnly` session cookies (`SameSite=Lax`, `Secure` in HTTPS/production), strict full-name validation for student quiz submissions, IP-based anti-bruteforce lockout, and sliding-window rate limiting on login, quiz submission, and webhook endpoints (proxy-aware via `X-Forwarded-For` / `X-Real-IP`).

## Consequences

- **Positive**: Instant classroom onboarding; trivial self-hosting; supports both open community courses and gated university cohorts on the same instance.
- **Negative**: Shared course passwords cannot cryptographically prevent impersonation across students; single-attempt exam deduplication relies on **Normalized Student Key** matching.
- **Deferred**: Individual accounts and OIDC/SSO integration may be evaluated post-v1 as an optional auth provider.
