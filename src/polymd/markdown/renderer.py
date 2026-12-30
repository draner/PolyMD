"""Markdown rendering pipeline with alerts, Mermaid, KaTeX, Pygments, and TOC."""

from __future__ import annotations

import html
import re
import secrets
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field

import markdown as md_lib
from pygments import highlight  # type: ignore[import-untyped]
from pygments.formatters import HtmlFormatter  # type: ignore[import-untyped]
from pygments.lexers import TextLexer, get_lexer_by_name  # type: ignore[import-untyped]
from pygments.util import ClassNotFound  # type: ignore[import-untyped]

_ALERT_DEFAULT_TITLES: dict[str, str] = {
    "note": "Note",
    "tip": "Tip",
    "important": "Important",
    "warning": "Warning",
    "caution": "Caution",
}


@dataclass(frozen=True)
class RenderLabels:
    """Localized UI labels emitted by ``render_markdown``."""

    copy: str = "Copy"
    copied: str = "Copied"
    copy_code: str = "Copy code"
    diagram: str = "Diagram"
    alert_titles: Mapping[str, str] = field(default_factory=lambda: dict(_ALERT_DEFAULT_TITLES))


DEFAULT_RENDER_LABELS = RenderLabels()

_FENCE_OPEN_RE = re.compile(r"^([ \t]{0,3})(`{3,}|~{3,})([^\n]*)$")
_ALERT_HEADER_RE = re.compile(
    r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\](?:[ \t]+(.*))?$",
    re.IGNORECASE,
)
_INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.DOTALL)
_DISPLAY_DOLLAR_RE = re.compile(r"(?<!\\)\$\$(.+?)(?<!\\)\$\$", re.DOTALL)
_DISPLAY_BRACKET_RE = re.compile(r"(?<!\\)\\\[(.+?)(?<!\\)\\\]", re.DOTALL)
_INLINE_PAREN_RE = re.compile(r"(?<!\\)\\\((.+?)(?<!\\)\\\)", re.DOTALL)
_INLINE_DOLLAR_RE = re.compile(
    r"(?<![\\$])\$(?!\s)(?:\\.|[^$\\\n])+?(?<!\s)(?<!\\)\$(?!\d|\$)"
)
_HEADING_RE = re.compile(r"<h([23])(?:\s[^>]*)?>(.*?)</h\1>", re.DOTALL | re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CODE_BLOCK_STRIP_RE = re.compile(r"<(?:pre|code)\b[^>]*>.*?</(?:pre|code)>", re.DOTALL | re.IGNORECASE)
_MERMAID_MARKER_RE = re.compile(r'class=["\'][^"\']*\b(?:polymd-mermaid|mermaid)\b[^"\']*["\']', re.IGNORECASE)
_TASK_ITEM_RE = re.compile(r"(<li(?P<attrs>[^>]*)>)(?P<lead>\s*(?:<p>)?)\[(?P<mark>[ xX])\]\s+")
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_NBSP_RE = re.compile(r"[\u00a0\u202f]")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

_PYGMENTS_FORMATTER = HtmlFormatter(nowrap=False, cssclass="highlight")


@dataclass(frozen=True)
class TocEntry:
    """Table-of-contents heading extracted from rendered ``h2``/``h3`` elements."""

    level: int
    id: str
    text: str


@dataclass(frozen=True)
class RenderedMarkdown:
    """HTML output and extracted table of contents produced by ``render_markdown``."""

    html: str
    toc: tuple[TocEntry, ...]


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _clean_text_symbols(text: str) -> str:
    cleaned = _NBSP_RE.sub(" ", text)
    return _ZERO_WIDTH_RE.sub("", cleaned)


def _slugify(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    slug = _NON_ALNUM_RE.sub("-", ascii_text.lower()).strip("-")
    return slug or "section"


def _make_placeholder(prefix: str, store: dict[str, str], value: str) -> str:
    key = f"{prefix}{len(store)}END"
    store[key] = value
    return key


def _render_mermaid_block(code: str, labels: RenderLabels) -> str:
    escaped = html.escape(code, quote=False)
    diagram_label = html.escape(labels.diagram, quote=True)
    return (
        f'<div class="polymd-mermaid" role="img" aria-label="{diagram_label}">'
        f'<pre class="mermaid">{escaped}</pre></div>'
    )


def _render_code_block(code: str, info: str, labels: RenderLabels) -> str:
    lang = info.strip().split(maxsplit=1)[0] if info.strip() else ""
    lexer = TextLexer()
    if lang:
        try:
            lexer = get_lexer_by_name(lang, stripall=False)
        except ClassNotFound:
            lexer = TextLexer()
    pygments_html = highlight(code, lexer, _PYGMENTS_FORMATTER).rstrip("\n")
    data_lang = html.escape(lang.lower() if lang else "text", quote=True)
    badge_label = html.escape(lang if lang else "text", quote=False)
    copy_text = html.escape(labels.copy, quote=False)
    copied_attr = html.escape(labels.copied, quote=True)
    copy_aria = html.escape(labels.copy_code, quote=True)
    return (
        f'<div class="polymd-code-block" data-language="{data_lang}">'
        f'<div class="polymd-code-header">'
        f'<span class="polymd-code-lang">{badge_label}</span>'
        f'<button type="button" class="polymd-copy-btn" aria-label="{copy_aria}" '
        f'data-copied-label="{copied_attr}" data-copy-code>'
        f"{copy_text}</button>"
        f"</div>"
        f"{pygments_html}"
        f"</div>"
    )


def _extract_fenced_blocks(
    text: str,
    prefix: str,
    block_store: dict[str, str],
    *,
    preserve_raw: bool = False,
    labels: RenderLabels = DEFAULT_RENDER_LABELS,
) -> str:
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
        info = match.group(3)
        close_re = re.compile(rf"^[ \t]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$")

        code_lines: list[str] = []
        raw_lines: list[str] = [line]
        idx += 1
        while idx < total:
            current = lines[idx]
            raw_lines.append(current)
            if close_re.match(current):
                idx += 1
                break
            code_lines.append(current)
            idx += 1

        if preserve_raw:
            token = _make_placeholder(prefix, block_store, "\n".join(raw_lines))
            out.append(token)
        else:
            code_body = "\n".join(code_lines)
            lang = info.strip().split(maxsplit=1)[0].lower() if info.strip() else ""
            if lang == "mermaid":
                rendered = _render_mermaid_block(code_body, labels)
            else:
                rendered = _render_code_block(code_body, info, labels)
            token = _make_placeholder(prefix, block_store, rendered)
            out.extend(["", token, ""])

    return "\n".join(out)


def _protect_inline_code(
    text: str,
    prefix: str,
    store: dict[str, str],
    *,
    render_html: bool,
) -> str:
    def _replace(match: re.Match[str]) -> str:
        raw = match.group(0)
        if not render_html:
            return _make_placeholder(prefix, store, raw)
        content = match.group(2)
        if content.startswith(" ") and content.endswith(" ") and len(content) > 2:
            content = content[1:-1]
        return _make_placeholder(prefix, store, f"<code>{html.escape(content, quote=False)}</code>")

    return _INLINE_CODE_RE.sub(_replace, text)


def _protect_math(text: str, prefix: str, store: dict[str, str]) -> str:
    def _escape_math(match: re.Match[str]) -> str:
        return _make_placeholder(prefix, store, html.escape(match.group(0), quote=False))

    result = _DISPLAY_DOLLAR_RE.sub(_escape_math, text)
    result = _DISPLAY_BRACKET_RE.sub(_escape_math, result)
    result = _INLINE_PAREN_RE.sub(_escape_math, result)
    result = _INLINE_DOLLAR_RE.sub(_escape_math, result)
    return result


def _strip_quote_prefix(line: str) -> str:
    if line.startswith("> "):
        return line[2:]
    if line.startswith(">"):
        return line[1:]
    return line


def _transform_github_alerts(
    text: str,
    block_prefix: str,
    inline_prefix: str,
    block_store: dict[str, str],
    inline_store: dict[str, str],
    labels: RenderLabels,
) -> str:
    lines = text.split("\n")
    out: list[str] = []
    idx = 0
    total = len(lines)

    while idx < total:
        line = lines[idx]
        if not line.lstrip(" ").startswith(">"):
            out.append(line)
            idx += 1
            continue

        quote_lines: list[str] = []
        while idx < total and lines[idx].lstrip(" ").startswith(">"):
            quote_lines.append(lines[idx])
            idx += 1

        first_content = _strip_quote_prefix(quote_lines[0].lstrip(" ")).strip()
        header_match = _ALERT_HEADER_RE.match(first_content)
        if not header_match:
            out.extend(quote_lines)
            continue

        kind = header_match.group(1).lower()
        custom_title = (header_match.group(2) or "").strip()
        default_title = labels.alert_titles.get(kind, _ALERT_DEFAULT_TITLES[kind])
        title = custom_title if custom_title else default_title
        escaped_title = html.escape(title, quote=False)

        inner_md = "\n".join(_strip_quote_prefix(qline.lstrip(" ")) for qline in quote_lines[1:])
        inner_html = _render_fragment(
            inner_md, block_prefix, inline_prefix, block_store, inline_store, labels
        )
        alert_html = (
            f'<div class="polymd-alert polymd-alert-{kind}" role="note">'
            f'<p class="polymd-alert-title">{escaped_title}</p>'
            f"{inner_html}"
            f"</div>"
        )
        token = _make_placeholder(block_prefix, block_store, alert_html)
        out.extend(["", token, ""])

    return "\n".join(out)


def _convert_task_lists(rendered_html: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        attrs = match.group("attrs")
        lead = match.group("lead")
        checked = match.group("mark").lower() == "x"
        if 'class="' in attrs:
            new_attrs = attrs.replace('class="', 'class="task-list-item ', 1)
        else:
            new_attrs = f'{attrs} class="task-list-item"'
        checked_attr = " checked" if checked else ""
        checkbox = (
            f'<input type="checkbox" class="task-list-item-checkbox" disabled{checked_attr} /> '
        )
        return f"<li{new_attrs}>{lead}{checkbox}"

    return _TASK_ITEM_RE.sub(_replace, rendered_html)


def _render_fragment(
    text: str,
    block_prefix: str,
    inline_prefix: str,
    block_store: dict[str, str],
    inline_store: dict[str, str],
    labels: RenderLabels,
) -> str:
    protected = _extract_fenced_blocks(text, block_prefix, block_store, labels=labels)
    protected = _protect_inline_code(protected, inline_prefix, inline_store, render_html=True)
    protected = _protect_math(protected, inline_prefix, inline_store)
    protected = _transform_github_alerts(
        protected, block_prefix, inline_prefix, block_store, inline_store, labels
    )

    converter = md_lib.Markdown(extensions=["tables", "fenced_code"])
    rendered = converter.convert(protected)
    return _convert_task_lists(rendered)


def _unwrap_block_placeholders(rendered_html: str, block_store: dict[str, str]) -> str:
    result = rendered_html
    for key, value in reversed(list(block_store.items())):
        result = result.replace(f"<p>{key}</p>", value)
        result = result.replace(key, value)
    return result


def _restore_inline_placeholders(rendered_html: str, inline_store: dict[str, str]) -> str:
    result = rendered_html
    for key, value in inline_store.items():
        result = result.replace(key, value)
    return result


def _add_heading_anchors_and_toc(
    rendered_html: str,
    inline_store: dict[str, str],
) -> tuple[str, tuple[TocEntry, ...]]:
    toc_entries: list[TocEntry] = []
    used_ids: set[str] = set()

    def _replace(match: re.Match[str]) -> str:
        level = int(match.group(1))
        inner_html = match.group(2)
        restored_inner = _restore_inline_placeholders(inner_html, inline_store)
        plain_text = html.unescape(_HTML_TAG_RE.sub("", restored_inner)).strip()
        base_id = _slugify(plain_text)
        candidate = base_id
        suffix = 2
        while candidate in used_ids:
            candidate = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(candidate)
        toc_entries.append(TocEntry(level=level, id=candidate, text=plain_text))
        return f'<h{level} id="{candidate}">{inner_html}</h{level}>'

    updated_html = _HEADING_RE.sub(_replace, rendered_html)
    return updated_html, tuple(toc_entries)


def normalize_symbols(text: str) -> str:
    """Normalize CRLF/CR newlines and stray invisible/non-breaking spaces outside code."""
    normalized = _normalize_newlines(text)
    prefix = f"POLYMDNORM{secrets.token_hex(6)}K"
    raw_store: dict[str, str] = {}

    protected = _extract_fenced_blocks(normalized, prefix, raw_store, preserve_raw=True)
    protected = _protect_inline_code(protected, prefix, raw_store, render_html=False)
    cleaned = _clean_text_symbols(protected)

    for key, value in raw_store.items():
        cleaned = cleaned.replace(key, value)
    return cleaned


def render_markdown(
    markdown_text: str,
    *,
    labels: RenderLabels | None = None,
) -> RenderedMarkdown:
    """Render Markdown body (without frontmatter) into accessible HTML and TOC entries."""
    resolved_labels = labels if labels is not None else DEFAULT_RENDER_LABELS
    normalized = normalize_symbols(markdown_text)
    block_prefix = f"POLYMDBLK{secrets.token_hex(6)}K"
    inline_prefix = f"POLYMDINL{secrets.token_hex(6)}K"
    block_store: dict[str, str] = {}
    inline_store: dict[str, str] = {}

    rendered = _render_fragment(
        normalized, block_prefix, inline_prefix, block_store, inline_store, resolved_labels
    )
    with_anchors, toc = _add_heading_anchors_and_toc(rendered, inline_store)
    restored_blocks = _unwrap_block_placeholders(with_anchors, block_store)
    final_html = _restore_inline_placeholders(restored_blocks, inline_store)
    return RenderedMarkdown(html=final_html, toc=toc)


def detect_rich_assets(*html_fragments: str | None) -> tuple[bool, bool]:
    """Return ``(needs_mermaid, needs_katex)`` by inspecting rendered HTML fragments.

    Checks for Mermaid container/pre classes and KaTeX math delimiters outside
    ``<pre>`` and ``<code>`` elements so plain pages avoid loading heavy runtimes.
    """
    needs_mermaid = False
    needs_katex = False
    for fragment in html_fragments:
        if not fragment:
            continue
        if not needs_mermaid and _MERMAID_MARKER_RE.search(fragment):
            needs_mermaid = True
        if not needs_katex:
            stripped = _CODE_BLOCK_STRIP_RE.sub(" ", fragment)
            if (
                _DISPLAY_DOLLAR_RE.search(stripped)
                or _DISPLAY_BRACKET_RE.search(stripped)
                or _INLINE_PAREN_RE.search(stripped)
                or _INLINE_DOLLAR_RE.search(stripped)
            ):
                needs_katex = True
        if needs_mermaid and needs_katex:
            break
    return needs_mermaid, needs_katex
