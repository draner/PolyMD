"""Sanitizer and typed parser for Cohort ``report`` Markdown directories."""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from polymd.markdown.exceptions import DocumentParseError
from polymd.markdown.exporter import confine_path_to_course
from polymd.markdown.frontmatter import split_frontmatter
from polymd.markdown.models import Diagnostic
from polymd.markdown.renderer import RenderLabels, render_markdown


@dataclass(frozen=True)
class ReportCriterion:
    """Single grading criterion declared in a Cohort Report ``README.md``."""

    key: str
    label: str
    max_score: float


@dataclass(frozen=True)
class CohortSummary:
    """Parsed Cohort Report overview (``README.md``)."""

    cohort: str
    date: str
    max_score: float
    criteria: tuple[ReportCriterion, ...]
    bonus_label: str | None
    bonus_max: float | None
    checks: tuple[str, ...]
    raw_markdown: str
    html: str


@dataclass(frozen=True)
class TeamReport:
    """Parsed individual evaluation report (``report_*.md``)."""

    id: str
    name: str
    subtitle: str
    members: tuple[str, ...]
    scores: dict[str, float]
    bonus: float
    final_score: float
    rank: int
    level: str
    filename: str
    rel_path: str
    raw_markdown: str
    sanitized_markdown: str
    html: str


@dataclass(frozen=True)
class CohortReportDocument:
    """Complete parsed Cohort Report directory with ranked reports and diagnostics."""

    summary: CohortSummary
    reports: tuple[TeamReport, ...]
    diagnostics: tuple[Diagnostic, ...]

_FENCE_OPEN_RE = re.compile(r"^([ \t]{0,3})(`{3,}|~{3,})([^\n]*)$")
_INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.DOTALL)

_DANGEROUS_BLOCK_TAGS = (
    "script",
    "style",
    "iframe",
    "object",
    "applet",
    "svg",
    "form",
    "noscript",
)
_DANGEROUS_BLOCK_RE = re.compile(
    rf"<({'|'.join(_DANGEROUS_BLOCK_TAGS)})\b[^>]*>.*?</\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_DANGEROUS_STANDALONE_TAGS = (
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "applet",
    "svg",
    "form",
    "noscript",
    "base",
    "meta",
    "link",
    "input",
    "button",
    "textarea",
    "select",
)
_DANGEROUS_STANDALONE_RE = re.compile(
    rf"</?(?:{'|'.join(_DANGEROUS_STANDALONE_TAGS)})\b[^>]*>",
    re.IGNORECASE,
)
_HTML_TAG_RE = re.compile(r"<[a-zA-Z][^>]*>")
_EVENT_ATTR_RE = re.compile(
    r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
    re.IGNORECASE,
)
_DANGEROUS_URL_ATTR_RE = re.compile(
    r"""\s+(?:href|src|action|formaction|xlink:href|data)\s*=\s*(?:"\s*(?:javascript|vbscript|data\s*:\s*text/html)[^"]*"|'\s*(?:javascript|vbscript|data\s*:\s*text/html)[^']*'|\s*(?:javascript|vbscript|data\s*:\s*text/html)[^\s>]+)""",
    re.IGNORECASE,
)
_DANGEROUS_MD_LINK_RE = re.compile(
    r"(\]\(\s*)(?:javascript|vbscript|data\s*:\s*text/html)[^)\s]*(?:\s+(?:\"[^\"]*\"|'[^']*'))?(\s*\))",
    re.IGNORECASE,
)


def _protect_code_regions(text: str, prefix: str, store: dict[str, str]) -> str:
    lines = text.split("\n")
    out: list[str] = []
    idx = 0
    total = len(lines)

    while idx < total:
        line = lines[idx]
        match = _FENCE_OPEN_RE.match(line)
        if not match:
            out.append(line)
            idx += 1
            continue

        fence_seq = match.group(2)
        fence_char = fence_seq[0]
        fence_len = len(fence_seq)
        close_re = re.compile(rf"^[ \t]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$")

        raw_lines = [line]
        idx += 1
        while idx < total:
            current = lines[idx]
            raw_lines.append(current)
            if close_re.match(current):
                idx += 1
                break
            idx += 1

        token = f"{prefix}{len(store)}END"
        store[token] = "\n".join(raw_lines)
        out.append(token)

    without_fences = "\n".join(out)

    def _replace_inline(m: re.Match[str]) -> str:
        token = f"{prefix}{len(store)}END"
        store[token] = m.group(0)
        return token

    return _INLINE_CODE_RE.sub(_replace_inline, without_fences)


def _strip_tag_attributes(match: re.Match[str]) -> str:
    tag = match.group(0)
    tag = _EVENT_ATTR_RE.sub("", tag)
    return _DANGEROUS_URL_ATTR_RE.sub("", tag)


def sanitize_report_markdown(raw_markdown: str) -> str:
    """Strip active/dangerous HTML from report Markdown while preserving readable prose.

    Removes ``<script>``, ``<style>``, ``<iframe>``, ``<object>``, ``<embed>``,
    ``<applet>``, ``<svg>``, form/metadata tags, inline ``on*=`` event handlers,
    and ``javascript:`` / ``vbscript:`` / ``data:text/html`` URL attributes
    outside fenced and inline code regions.
    """
    prefix = f"POLYMDRPT{secrets.token_hex(6)}K"
    store: dict[str, str] = {}
    cleaned = _protect_code_regions(raw_markdown, prefix, store)

    # Iterate to fixed point to defeat nested-tag bypasses like <scr<script>ipt>.
    for _ in range(8):
        updated = _DANGEROUS_BLOCK_RE.sub("", cleaned)
        updated = _DANGEROUS_STANDALONE_RE.sub("", updated)
        updated = _HTML_TAG_RE.sub(_strip_tag_attributes, updated)
        updated = _DANGEROUS_MD_LINK_RE.sub(r"\1\2", updated)
        if updated == cleaned:
            break
        cleaned = updated

    for token, original in store.items():
        cleaned = cleaned.replace(token, original)
    return cleaned


def _as_str(value: Any, default: str = "") -> str:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, (str, int, float)):
        return str(value).strip()
    return default


def _as_optional_str(value: Any) -> str | None:
    text = _as_str(value)
    return text or None


def _as_float(
    value: Any,
    *,
    default: float,
    field: str,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> float:
    if value is None:
        return default
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            pass
    diagnostics.append(
        Diagnostic(
            severity="warning",
            code="invalid_frontmatter_field",
            message=f"Report frontmatter field '{field}' should be numeric, got {value!r}.",
            path=rel_path,
        )
    )
    return default


def _as_str_tuple(
    value: Any,
    *,
    field: str,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="invalid_frontmatter_field",
                message=f"Report frontmatter field '{field}' should be a list, got {type(value).__name__}.",
                path=rel_path,
            )
        )
        return ()
    return tuple(text for item in value if (text := _as_str(item)))


def _parse_criteria(
    raw_criteria: Any,
    *,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> tuple[ReportCriterion, ...]:
    if raw_criteria is None:
        return ()
    if not isinstance(raw_criteria, list):
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="invalid_frontmatter_field",
                message=(
                    f"Report frontmatter field 'criteria' should be a list, "
                    f"got {type(raw_criteria).__name__}."
                ),
                path=rel_path,
            )
        )
        return ()

    criteria: list[ReportCriterion] = []
    for idx, entry in enumerate(raw_criteria):
        if not isinstance(entry, dict):
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="invalid_frontmatter_field",
                    message=f"Report criterion #{idx + 1} should be a mapping.",
                    path=rel_path,
                )
            )
            continue
        key = _as_str(entry.get("key"))
        if not key:
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="invalid_frontmatter_field",
                    message=f"Report criterion #{idx + 1} is missing a 'key'.",
                    path=rel_path,
                )
            )
            continue
        label = _as_str(entry.get("label"), default=key)
        max_raw = entry.get("max", entry.get("max_score"))
        max_val = _as_float(
            max_raw,
            default=0.0,
            field=f"criteria[{key}].max",
            rel_path=rel_path,
            diagnostics=diagnostics,
        )
        criteria.append(ReportCriterion(key=key, label=label, max_score=max_val))
    return tuple(criteria)


def _parse_scores(
    raw_scores: Any,
    *,
    rel_path: str,
    diagnostics: list[Diagnostic],
) -> dict[str, float]:
    if raw_scores is None:
        return {}
    if not isinstance(raw_scores, dict):
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="invalid_frontmatter_field",
                message=(
                    f"Report frontmatter field 'scores' should be a mapping, "
                    f"got {type(raw_scores).__name__}."
                ),
                path=rel_path,
            )
        )
        return {}
    scores: dict[str, float] = {}
    for k, v in raw_scores.items():
        key = _as_str(k)
        if not key:
            continue
        scores[key] = _as_float(
            v,
            default=0.0,
            field=f"scores.{key}",
            rel_path=rel_path,
            diagnostics=diagnostics,
        )
    return scores


def _parse_summary(
    safe_dir: Path,
    root: Path,
    diagnostics: list[Diagnostic],
    *,
    render_labels: RenderLabels | None = None,
) -> CohortSummary:
    readme_candidate = next(
        (p for p in safe_dir.iterdir() if p.name.lower() == "readme.md"),
        None,
    )
    if readme_candidate is None:
        rel_dir = safe_dir.relative_to(root).as_posix()
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="missing_report_readme",
                message="Cohort report directory is missing 'README.md'; using default summary.",
                path=rel_dir,
            )
        )
        return CohortSummary(
            cohort="",
            date="",
            max_score=20.0,
            criteria=(),
            bonus_label=None,
            bonus_max=None,
            checks=(),
            raw_markdown="",
            html="",
        )

    safe_readme = confine_path_to_course(readme_candidate, root, must_exist=True)
    rel_path = safe_readme.relative_to(root).as_posix()
    parsed = split_frontmatter(safe_readme.read_text(encoding="utf-8"), source=rel_path)
    meta = parsed.metadata

    max_score = _as_float(
        meta.get("max_score"),
        default=20.0,
        field="max_score",
        rel_path=rel_path,
        diagnostics=diagnostics,
    )
    bonus_max: float | None = None
    if meta.get("bonus_max") is not None:
        bonus_max = _as_float(
            meta.get("bonus_max"),
            default=0.0,
            field="bonus_max",
            rel_path=rel_path,
            diagnostics=diagnostics,
        )

    sanitized_body = sanitize_report_markdown(parsed.body)
    rendered = render_markdown(sanitized_body, labels=render_labels)
    return CohortSummary(
        cohort=_as_str(meta.get("cohort")),
        date=_as_str(meta.get("date")),
        max_score=max_score,
        criteria=_parse_criteria(meta.get("criteria"), rel_path=rel_path, diagnostics=diagnostics),
        bonus_label=_as_optional_str(meta.get("bonus_label")),
        bonus_max=bonus_max,
        checks=_as_str_tuple(
            meta.get("checks"),
            field="checks",
            rel_path=rel_path,
            diagnostics=diagnostics,
        ),
        raw_markdown=parsed.body,
        html=rendered.html,
    )


def _assign_competition_ranks(reports: list[TeamReport]) -> tuple[TeamReport, ...]:
    ordered = sorted(reports, key=lambda r: (-r.final_score, r.id.lower(), r.filename.lower()))
    ranked: list[TeamReport] = []
    prev_score: float | None = None
    current_rank = 0
    for position, report in enumerate(ordered, start=1):
        if prev_score is None or report.final_score != prev_score:
            current_rank = position
            prev_score = report.final_score
        ranked.append(replace(report, rank=current_rank))
    return tuple(ranked)


def parse_cohort_report(
    dir_path: Path,
    course_root: Path,
    *,
    render_labels: RenderLabels | None = None,
) -> CohortReportDocument:
    """Parse a Cohort Report directory (``README.md`` + ``report_*.md``) confined to ``course_root``.

    - Reads cohort summary frontmatter from ``README.md`` (emitting a ``warning``
      diagnostic with default ``max_score=20.0`` if absent).
    - Reads individual ``report_*.md`` files, computing ``final_score`` as
      ``min(max_score, sum(scores.values()) + bonus)`` when omitted or capping
      explicit values at ``max_score``.
    - Assigns descending competition ranks (``1, 1, 3`` for ties).
    - Produces sanitized downloadable Markdown and safe rendered HTML.
    """
    safe_dir = confine_path_to_course(dir_path, course_root, must_exist=True)
    if not safe_dir.is_dir():
        raise DocumentParseError(f"Cohort report path is not a directory: {safe_dir}")

    root = course_root.resolve()
    diagnostics: list[Diagnostic] = []
    summary = _parse_summary(safe_dir, root, diagnostics, render_labels=render_labels)

    report_files = sorted(
        (
            entry
            for entry in safe_dir.iterdir()
            if entry.name.lower().startswith("report_") and entry.suffix.lower() == ".md"
        ),
        key=lambda p: p.name.lower(),
    )

    reports: list[TeamReport] = []
    for entry in report_files:
        safe_file = confine_path_to_course(entry, root, must_exist=True)
        if not safe_file.is_file():
            continue
        rel_path = safe_file.relative_to(root).as_posix()
        parsed = split_frontmatter(safe_file.read_text(encoding="utf-8"), source=rel_path)
        meta = parsed.metadata
        stem = safe_file.stem

        report_id = _as_str(meta.get("id")) or stem
        name = _as_str(meta.get("name")) or report_id
        subtitle = _as_str(meta.get("subtitle"))
        members = _as_str_tuple(
            meta.get("members"),
            field="members",
            rel_path=rel_path,
            diagnostics=diagnostics,
        )
        scores = _parse_scores(meta.get("scores"), rel_path=rel_path, diagnostics=diagnostics)
        bonus = _as_float(
            meta.get("bonus"),
            default=0.0,
            field="bonus",
            rel_path=rel_path,
            diagnostics=diagnostics,
        )

        if meta.get("final_score") is None:
            raw_final = sum(scores.values()) + bonus
        else:
            raw_final = _as_float(
                meta.get("final_score"),
                default=sum(scores.values()) + bonus,
                field="final_score",
                rel_path=rel_path,
                diagnostics=diagnostics,
            )
        final_score = min(summary.max_score, raw_final)
        level = _as_str(meta.get("level"))

        sanitized = sanitize_report_markdown(parsed.body)
        rendered = render_markdown(sanitized, labels=render_labels)

        reports.append(
            TeamReport(
                id=report_id,
                name=name,
                subtitle=subtitle,
                members=members,
                scores=scores,
                bonus=bonus,
                final_score=final_score,
                rank=0,
                level=level,
                filename=safe_file.name,
                rel_path=rel_path,
                raw_markdown=parsed.body,
                sanitized_markdown=sanitized,
                html=rendered.html,
            )
        )

    return CohortReportDocument(
        summary=summary,
        reports=_assign_competition_ranks(reports),
        diagnostics=tuple(diagnostics),
    )

