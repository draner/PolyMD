# ADR-0007: Privacy-Preserving Gradebook and Score Aggregation

- **Status**: Accepted
- **Date**: 2026-12-30

## Context

In `v0.1.0`, teacher analytics aggregated every **Quiz Submission** for a **Course** together, merging question numbers across distinct quizzes, capping the visible table at the latest 50 rows, and offering only a raw CSV export embedding `answers_json`. For `v0.2.0`, instructors need per-quiz analytics, distractor breakdowns, per-student averages across all quizzes, and spreadsheet-friendly exports without breaking [ADR-0002](0002-passwordless-public-and-course-scoped-auth.md)'s zero-registration model or adding heavy export dependencies.

## Decision

PolyMD implements a **privacy-preserving Gradebook and analytics layer** built strictly on persisted **Quiz Submissions** and optional **Cohort Reports**:

1. **No student accounts or behavioral tracking**: Analytics never require user accounts, cookies beyond existing session roles, or reading/attendance telemetry. Rows are grouped by **Normalized Student Key**, and optional **Cohort Reports** are matched solely by normalizing declared `members` names.
2. **Score Aggregation Policy**: For multi-attempt quizzes (`single_attempt: false`), `best` (highest score; tie-break: most recent submission) is the default **Score Aggregation Policy**, with `latest` and `first` selectable consistently across the UI, API, and exports. Per-quiz statistics always distinguish total attempts from distinct students.
3. **Student averages and Cohort Report separation**:
   - The primary per-student average is the unweighted mean percentage over **attempted** quizzes (shown alongside `completed / total`).
   - A secondary all-configured-quizzes average treats unattempted quizzes as `0%` for summative contexts.
   - All quizzes carry equal percentage weight in `v0.2.0`.
   - When a **Cohort Report** matches a student's **Normalized Student Key**, its score appears in a dedicated informational column and is **never merged** into quiz averages.
4. **Archived quizzes**: Submissions whose `quiz_id` is no longer present in `course.yaml` remain visible in analytics and the **Gradebook** with an archived badge rather than being silently hidden.
5. **Safe submission cleanup without score tampering**: `teacher` and `super-admin` roles may delete an individual **Quiz Submission** after explicit confirmation (to unblock accidental single-attempt submissions or remove typos). Manual score editing and bulk quiz-wide wipes are disallowed in `v0.2.0` to preserve server-side grading integrity and prevent accidental data loss.
6. **Lightweight exports**: Beyond the existing backward-compatible `/api/c/{slug}/admin/quiz/export.csv`, PolyMD provides:
   - **Gradebook CSV** (one row per student with per-quiz score/`%`, completion, averages, and optional **Cohort Report** score),
   - **Per-quiz detailed CSV** (one row per submission with one column per question),
   - **Excel compatibility** via optional UTF-8 BOM and `comma|semicolon` delimiter,
   - **Structured analytical JSON** containing per-quiz stats (mean, median, min/max, score distribution, per-question accuracy and option breakdown), the student matrix, and submissions.

## Considered Options

- **Student accounts with login/email**: Rejected to preserve [ADR-0002](0002-passwordless-public-and-course-scoped-auth.md)'s zero-registration, GDPR-friendly design.
- **`latest`-only aggregation**: Rejected because formative practice quizzes encourage retrying until mastery, making `best` a fairer default while still exposing `latest` and `first`.
- **Automatically merging Cohort Report scores into quiz averages**: Rejected because rubric-based project evaluations and automated MCQs measure different things and often carry different institutional weights.
- **Manual score overrides or bulk "clear quiz" action**: Rejected to protect server-side grading trustworthiness and eliminate accidental deletion of an entire cohort's exam.
- **Bundling XLSX (`openpyxl`), PDF generators, or LMS-specific formats (Moodle/Canvas)**: Rejected to keep the Python runtime lightweight and cover spreadsheet workflows via BOM/delimiter CSV and JSON.

## Consequences

- **Positive**: Zero database schema migration is required to support distractor analysis and per-question CSV exports because `answers_json` already stores `selected` and `correct` maps.
- **Negative**: Name typos still require manual deletion of the erroneous **Quiz Submission**, and weighted grading schemes must be applied externally in a spreadsheet if needed.
