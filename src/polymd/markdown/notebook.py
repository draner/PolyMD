"""Typed ``nbformat`` v4 Jupyter Notebook parser and strict HTML/SVG XSS sanitizers."""

from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Literal

from pygments import highlight  # type: ignore[import-untyped]
from pygments.formatters import HtmlFormatter  # type: ignore[import-untyped]
from pygments.lexers import TextLexer, get_lexer_by_name  # type: ignore[import-untyped]
from pygments.util import ClassNotFound  # type: ignore[import-untyped]

from polymd.markdown.exceptions import DocumentParseError
from polymd.markdown.models import Diagnostic
from polymd.markdown.renderer import (
    DEFAULT_RENDER_LABELS,
    RenderLabels,
    TocEntry,
    render_markdown,
)

MAX_NOTEBOOK_BYTES = 5 * 1024 * 1024  # 5 MB warning threshold

NotebookCellType = Literal["markdown", "code", "raw"]
NotebookOutputType = Literal["stream", "execute_result", "display_data", "error"]

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_H1_RE = re.compile(r"^\s*#\s+(.+?)\s*#*\s*$", re.MULTILINE)
_BASE64_RE = re.compile(r"^[A-Za-z0-9+/=]+$")
_CTRL_AND_WS_RE = re.compile(r"[\x00-\x20\x7f]+")
_SAFE_IMAGE_DATA_URI_RE = re.compile(
    r"^data:image/(?:png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=\s]+$",
    re.IGNORECASE,
)
_LOCAL_ID_REF_RE = re.compile(r"^#[A-Za-z_][A-Za-z0-9_.:-]*$")
_URI_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*:")
_UNSAFE_STYLE_RE = re.compile(
    r"(?:expression\s*\(|javascript\s*:|vbscript\s*:|url\s*\(|@import|behavior\s*:|-moz-binding)",
    re.IGNORECASE,
)

_PYGMENTS_FORMATTER = HtmlFormatter(nowrap=False, cssclass="highlight")

_DROP_HTML_SUBTREE_TAGS = frozenset(
    {
        "script",
        "style",
        "iframe",
        "object",
        "embed",
        "applet",
        "form",
        "meta",
        "base",
        "link",
        "foreignobject",
        "title",
        "noscript",
        "textarea",
        "template",
        "button",
        "input",
        "select",
        "option",
        "handler",
        "listener",
    }
)
_DROP_SVG_SUBTREE_TAGS = frozenset(
    {
        "script",
        "style",
        "iframe",
        "object",
        "embed",
        "applet",
        "form",
        "meta",
        "base",
        "link",
        "foreignobject",
        "animate",
        "set",
        "animatetransform",
        "animatemotion",
        "mpath",
        "discard",
        "handler",
        "listener",
    }
)
_HTML_VOID_TAGS = frozenset(
    {
        "area",
        "br",
        "col",
        "hr",
        "img",
        "source",
        "track",
        "wbr",
    }
)
_HTML_DROP_VOID_TAGS = frozenset({"embed", "meta", "base", "link", "input"})
_ALLOWED_HTML_TAGS = frozenset(
    {
        "a",
        "abbr",
        "b",
        "blockquote",
        "br",
        "caption",
        "cite",
        "code",
        "col",
        "colgroup",
        "dd",
        "del",
        "details",
        "dfn",
        "div",
        "dl",
        "dt",
        "em",
        "figcaption",
        "figure",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "i",
        "img",
        "ins",
        "kbd",
        "li",
        "mark",
        "ol",
        "p",
        "pre",
        "q",
        "s",
        "samp",
        "small",
        "span",
        "strong",
        "sub",
        "summary",
        "sup",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "tr",
        "u",
        "ul",
        "var",
        "wbr",
    }
)
_ALLOWED_SVG_TAGS = frozenset(
    {
        "a",
        "circle",
        "clippath",
        "defs",
        "desc",
        "ellipse",
        "fecomposite",
        "feflood",
        "fegaussianblur",
        "femerge",
        "femergenode",
        "feoffset",
        "filter",
        "g",
        "image",
        "line",
        "lineargradient",
        "marker",
        "mask",
        "path",
        "pattern",
        "polygon",
        "polyline",
        "radialgradient",
        "rect",
        "stop",
        "svg",
        "symbol",
        "text",
        "textpath",
        "title",
        "tspan",
        "use",
    }
)
_SVG_TAG_CASE_MAP: dict[str, str] = {
    "clippath": "clipPath",
    "fecomposite": "feComposite",
    "feflood": "feFlood",
    "fegaussianblur": "feGaussianBlur",
    "femerge": "feMerge",
    "femergenode": "feMergeNode",
    "feoffset": "feOffset",
    "lineargradient": "linearGradient",
    "radialgradient": "radialGradient",
    "textpath": "textPath",
}
_SVG_ATTR_CASE_MAP: dict[str, str] = {
    "attributename": "attributeName",
    "clippathunits": "clipPathUnits",
    "gradienttransform": "gradientTransform",
    "gradientunits": "gradientUnits",
    "markerheight": "markerHeight",
    "markerunits": "markerUnits",
    "markerwidth": "markerWidth",
    "maskcontentunits": "maskContentUnits",
    "maskunits": "maskUnits",
    "patterncontentunits": "patternContentUnits",
    "patterntransform": "patternTransform",
    "patternunits": "patternUnits",
    "preserveaspectratio": "preserveAspectRatio",
    "refx": "refX",
    "refy": "refY",
    "spreadmethod": "spreadMethod",
    "stddeviation": "stdDeviation",
    "viewbox": "viewBox",
}
_URL_ATTRS = frozenset({"href", "src", "xlink:href", "poster", "cite", "data"})
_DROPPED_ATTRS = frozenset(
    {
        "srcdoc",
        "formaction",
        "action",
        "ping",
        "background",
        "dynsrc",
        "lowsrc",
        "xlink:actuate",
    }
)


def _strip_ansi(text: str) -> str:
    return _ANSI_ESCAPE_RE.sub("", text)


def _sanitize_url(tag_lower: str, attr_name: str, raw_value: str) -> str | None:
    stripped = raw_value.strip()
    if not stripped:
        return None
    compact = _CTRL_AND_WS_RE.sub("", stripped).lower()
    if tag_lower == "use" and attr_name in {"href", "xlink:href"}:
        return stripped if _LOCAL_ID_REF_RE.fullmatch(stripped) else None
    if tag_lower in {"img", "image"} and attr_name in {"src", "href", "xlink:href"}:
        if compact.startswith("data:"):
            return stripped if _SAFE_IMAGE_DATA_URI_RE.fullmatch(stripped) else None
        if compact.startswith("//") or _URI_SCHEME_RE.match(compact):
            return None
        return stripped
    if compact.startswith(("javascript:", "vbscript:", "livescript:", "mocha:", "blob:", "filesystem:")):
        return None
    if compact.startswith("data:"):
        if attr_name in {"src", "xlink:href"} and _SAFE_IMAGE_DATA_URI_RE.fullmatch(stripped):
            return stripped
        return None
    if compact.startswith("mailto:"):
        return stripped if attr_name == "href" else None
    return stripped


def _sanitize_style(raw_style: str) -> str | None:
    safe_decls: list[str] = []
    for part in raw_style.split(";"):
        decl = part.strip()
        if not decl or ":" not in decl:
            continue
        if _UNSAFE_STYLE_RE.search(decl):
            continue
        safe_decls.append(decl)
    return "; ".join(safe_decls) if safe_decls else None


class _StrictMarkupSanitizer(HTMLParser):
    """Allow-list HTML / SVG sanitizer built on Python's stdlib ``HTMLParser``."""

    def __init__(self, *, mode: Literal["html", "svg"]) -> None:
        super().__init__(convert_charrefs=True)
        self._mode = mode
        self._allowed_tags = _ALLOWED_HTML_TAGS if mode == "html" else _ALLOWED_SVG_TAGS
        self._drop_subtree_tags = (
            _DROP_HTML_SUBTREE_TAGS if mode == "html" else _DROP_SVG_SUBTREE_TAGS
        )
        self._parts: list[str] = []
        self._drop_stack: list[str] = []
        self._open_tags: list[str] = []

    def _emit_tag_name(self, tag_lower: str) -> str:
        if self._mode == "svg":
            return _SVG_TAG_CASE_MAP.get(tag_lower, tag_lower)
        return tag_lower

    def _sanitize_attrs(self, tag_lower: str, attrs: list[tuple[str, str | None]]) -> str:
        rendered: list[str] = []
        for raw_name, raw_value in attrs:
            attr_lower = raw_name.lower()
            if attr_lower.startswith("on") or attr_lower in _DROPPED_ATTRS:
                continue
            if attr_lower == "href" and self._mode == "svg" and tag_lower not in {"a", "use", "image"}:
                continue
            val = raw_value if raw_value is not None else ""
            if attr_lower in _URL_ATTRS:
                safe_url = _sanitize_url(tag_lower, attr_lower, val)
                if safe_url is None:
                    continue
                val = safe_url
            elif attr_lower == "style":
                safe_style = _sanitize_style(val)
                if safe_style is None:
                    continue
                val = safe_style
            emit_name = (
                _SVG_ATTR_CASE_MAP.get(attr_lower, attr_lower)
                if self._mode == "svg"
                else attr_lower
            )
            if raw_value is None:
                rendered.append(f" {emit_name}")
            else:
                rendered.append(f' {emit_name}="{html.escape(val, quote=True)}"')
        return "".join(rendered)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        if self._drop_stack:
            if (
                tag_lower in self._drop_subtree_tags
                and tag_lower not in _HTML_VOID_TAGS
                and tag_lower not in _HTML_DROP_VOID_TAGS
            ):
                self._drop_stack.append(tag_lower)
            return
        if tag_lower in self._drop_subtree_tags:
            if tag_lower not in _HTML_VOID_TAGS and tag_lower not in _HTML_DROP_VOID_TAGS:
                self._drop_stack.append(tag_lower)
            return
        if tag_lower not in self._allowed_tags:
            return
        emit_tag = self._emit_tag_name(tag_lower)
        attr_str = self._sanitize_attrs(tag_lower, attrs)
        if self._mode == "html" and tag_lower in _HTML_VOID_TAGS:
            self._parts.append(f"<{emit_tag}{attr_str}>")
        else:
            self._parts.append(f"<{emit_tag}{attr_str}>")
            self._open_tags.append(emit_tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        if self._drop_stack or tag_lower in self._drop_subtree_tags:
            return
        if tag_lower not in self._allowed_tags:
            return
        emit_tag = self._emit_tag_name(tag_lower)
        attr_str = self._sanitize_attrs(tag_lower, attrs)
        if self._mode == "svg":
            self._parts.append(f"<{emit_tag}{attr_str}/>")
        else:
            self._parts.append(f"<{emit_tag}{attr_str}>")

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if self._drop_stack:
            if tag_lower == self._drop_stack[-1]:
                self._drop_stack.pop()
            elif tag_lower in self._drop_stack:
                while self._drop_stack:
                    popped = self._drop_stack.pop()
                    if popped == tag_lower:
                        break
            return
        if tag_lower not in self._allowed_tags or (
            self._mode == "html" and tag_lower in _HTML_VOID_TAGS
        ):
            return
        emit_tag = self._emit_tag_name(tag_lower)
        if emit_tag in self._open_tags:
            while self._open_tags:
                popped = self._open_tags.pop()
                self._parts.append(f"</{popped}>")
                if popped == emit_tag:
                    break

    def handle_data(self, data: str) -> None:
        if not self._drop_stack:
            self._parts.append(html.escape(data, quote=False))

    def handle_comment(self, data: str) -> None:
        # Strip HTML/SVG comments to avoid comment-based parser confusion.
        return

    def get_clean(self) -> str:
        while self._open_tags:
            self._parts.append(f"</{self._open_tags.pop()}>")
        return "".join(self._parts)


def sanitize_notebook_html(raw_html: str) -> str:
    """Strictly sanitize pre-computed notebook ``text/html`` output."""
    sanitizer = _StrictMarkupSanitizer(mode="html")
    sanitizer.feed(raw_html)
    sanitizer.close()
    return sanitizer.get_clean()


def sanitize_notebook_svg(raw_svg: str) -> str:
    """Strictly sanitize pre-computed notebook ``image/svg+xml`` output."""
    sanitizer = _StrictMarkupSanitizer(mode="svg")
    sanitizer.feed(raw_svg)
    sanitizer.close()
    return sanitizer.get_clean()


def _join_source(raw: Any) -> str:
    if isinstance(raw, str):
        text = raw
    elif isinstance(raw, list) and all(isinstance(item, str) for item in raw):
        text = "".join(raw)
    else:
        raise DocumentParseError("Notebook cell source must be a string or list of strings.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _join_optional_text(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        return raw.replace("\r\n", "\n").replace("\r", "\n")
    if isinstance(raw, list) and all(isinstance(item, str) for item in raw):
        return "".join(raw).replace("\r\n", "\n").replace("\r", "\n")
    return None


def _sanitize_base64_image(raw: Any) -> str | None:
    text = _join_optional_text(raw)
    if text is None:
        return None
    compact = "".join(text.split())
    if not compact or not _BASE64_RE.fullmatch(compact):
        return None
    return compact


def _highlight_code(code: str, language: str) -> str:
    lexer = TextLexer()
    if language:
        try:
            lexer = get_lexer_by_name(language, stripall=False)
        except ClassNotFound:
            lexer = TextLexer()
    return highlight(code, lexer, _PYGMENTS_FORMATTER).rstrip("\n")


@dataclass(frozen=True)
class NotebookCellOutput:
    """Sanitized representation of a single ``nbformat`` v4 cell output."""

    output_type: NotebookOutputType
    name: str | None = None
    text: str | None = None
    execution_count: int | None = None
    ename: str | None = None
    evalue: str | None = None
    traceback: tuple[str, ...] = ()
    html: str | None = None
    svg: str | None = None
    image_png: str | None = None
    image_jpeg: str | None = None
    image_webp: str | None = None
    plain_text: str | None = None

    def to_payload_dict(self) -> dict[str, Any]:
        """Serialize as a safe ``nbformat`` v4 output dict with sanitized HTML/SVG."""
        if self.output_type == "stream":
            return {
                "output_type": "stream",
                "name": self.name or "stdout",
                "text": self.text or "",
            }
        if self.output_type == "error":
            return {
                "output_type": "error",
                "ename": self.ename or "Error",
                "evalue": self.evalue or "",
                "traceback": list(self.traceback),
            }
        data: dict[str, Any] = {}
        if self.plain_text is not None:
            data["text/plain"] = self.plain_text
        if self.html is not None:
            data["text/html"] = self.html
        if self.svg is not None:
            data["image/svg+xml"] = self.svg
        if self.image_png is not None:
            data["image/png"] = self.image_png
        if self.image_jpeg is not None:
            data["image/jpeg"] = self.image_jpeg
        if self.image_webp is not None:
            data["image/webp"] = self.image_webp
        result: dict[str, Any] = {
            "output_type": self.output_type,
            "data": data,
            "metadata": {},
        }
        if self.output_type == "execute_result":
            result["execution_count"] = self.execution_count
        return result


@dataclass(frozen=True)
class NotebookCell:
    """Immutable parsed representation of a single notebook cell."""

    id: str
    cell_type: NotebookCellType
    source: str
    execution_count: int | None = None
    editable: bool = True
    deletable: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)
    rendered_html: str = ""
    toc: tuple[TocEntry, ...] = ()
    outputs: tuple[NotebookCellOutput, ...] = ()


@dataclass(frozen=True)
class NotebookDocument:
    """Parsed ``nbformat`` v4 Python Notebook document."""

    title: str | None
    nbformat: int
    nbformat_minor: int
    language: str
    kernel_display_name: str | None
    source_sha256: str
    size_bytes: int
    metadata: dict[str, Any]
    cells: tuple[NotebookCell, ...]
    toc: tuple[TocEntry, ...]
    diagnostics: tuple[Diagnostic, ...]

    @property
    def markdown_html(self) -> str:
        """Return concatenated rendered HTML across all Markdown cells."""
        return "\n".join(
            cell.rendered_html for cell in self.cells if cell.cell_type == "markdown"
        )

    @property
    def markdown_text(self) -> str:
        """Return concatenated raw Markdown source across all Markdown cells."""
        return "\n\n".join(
            cell.source for cell in self.cells if cell.cell_type == "markdown"
        )

    def to_config_cells(self) -> list[dict[str, Any]]:
        """Serialize cells for the ``data-notebook-config`` JSON payload."""
        return [
            {
                "id": cell.id,
                "cell_type": cell.cell_type,
                "source": cell.source,
                "execution_count": cell.execution_count,
                "editable": cell.editable,
                "deletable": cell.deletable,
                "outputs": [out.to_payload_dict() for out in cell.outputs],
            }
            for cell in self.cells
        ]


def _parse_cell_outputs(raw_outputs: Any) -> tuple[NotebookCellOutput, ...]:
    if not isinstance(raw_outputs, list):
        return ()
    parsed: list[NotebookCellOutput] = []
    for item in raw_outputs:
        if not isinstance(item, dict):
            continue
        out_type = item.get("output_type")
        if out_type == "stream":
            stream_name = item.get("name")
            name = stream_name if stream_name in {"stdout", "stderr"} else "stdout"
            raw_text = _join_optional_text(item.get("text")) or ""
            parsed.append(
                NotebookCellOutput(
                    output_type="stream",
                    name=name,
                    text=_strip_ansi(raw_text),
                )
            )
        elif out_type == "error":
            raw_tb = item.get("traceback")
            tb_lines: tuple[str, ...] = ()
            if isinstance(raw_tb, list):
                tb_lines = tuple(
                    _strip_ansi(line) for line in raw_tb if isinstance(line, str)
                )
            ename = item.get("ename")
            evalue = item.get("evalue")
            parsed.append(
                NotebookCellOutput(
                    output_type="error",
                    ename=str(ename) if ename is not None else "Error",
                    evalue=_strip_ansi(str(evalue)) if evalue is not None else "",
                    traceback=tb_lines,
                )
            )
        elif out_type in {"execute_result", "display_data"}:
            data = item.get("data")
            if not isinstance(data, dict):
                continue
            raw_html = _join_optional_text(data.get("text/html"))
            raw_svg = _join_optional_text(data.get("image/svg+xml"))
            raw_plain = _join_optional_text(data.get("text/plain"))
            raw_exec_count = item.get("execution_count")
            exec_count = (
                raw_exec_count
                if isinstance(raw_exec_count, int) and not isinstance(raw_exec_count, bool)
                else None
            )
            parsed.append(
                NotebookCellOutput(
                    output_type=out_type,
                    execution_count=exec_count if out_type == "execute_result" else None,
                    plain_text=_strip_ansi(raw_plain) if raw_plain is not None else None,
                    html=sanitize_notebook_html(raw_html) if raw_html is not None else None,
                    svg=sanitize_notebook_svg(raw_svg) if raw_svg is not None else None,
                    image_png=_sanitize_base64_image(data.get("image/png")),
                    image_jpeg=_sanitize_base64_image(data.get("image/jpeg")),
                    image_webp=_sanitize_base64_image(data.get("image/webp")),
                )
            )
    return tuple(parsed)


def parse_notebook(
    path: Path,
    course_root: Path | None = None,
    *,
    render_labels: RenderLabels | None = None,
) -> NotebookDocument:
    """Parse an ``nbformat`` v4 ``.ipynb`` file into an immutable ``NotebookDocument``."""
    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise DocumentParseError(f"Failed to read notebook file {path}: {exc}") from exc

    source_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    size_bytes = len(raw_bytes)
    rel_display = (
        path.resolve().relative_to(course_root.resolve()).as_posix()
        if course_root is not None and path.resolve().is_relative_to(course_root.resolve())
        else path.name
    )

    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DocumentParseError(f"Notebook {rel_display} is not valid UTF-8: {exc}") from exc

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise DocumentParseError(f"Notebook {rel_display} contains invalid JSON: {exc}") from exc

    if not isinstance(payload, dict):
        raise DocumentParseError(f"Notebook {rel_display} root must be a JSON object.")

    nbformat_major = payload.get("nbformat")
    if nbformat_major != 4 or isinstance(nbformat_major, bool):
        raise DocumentParseError(
            f"Unsupported nbformat version in {rel_display}: expected 4, got {nbformat_major!r}."
        )
    raw_minor = payload.get("nbformat_minor", 0)
    nbformat_minor = (
        raw_minor if isinstance(raw_minor, int) and not isinstance(raw_minor, bool) else 0
    )

    raw_cells = payload.get("cells")
    if not isinstance(raw_cells, list):
        raise DocumentParseError(f"Notebook {rel_display} must contain a 'cells' array.")

    metadata_raw = payload.get("metadata")
    metadata: dict[str, Any] = dict(metadata_raw) if isinstance(metadata_raw, dict) else {}
    kernelspec = metadata.get("kernelspec")
    language_info = metadata.get("language_info")

    language = "python"
    kernel_display_name: str | None = None
    if isinstance(kernelspec, dict):
        ks_lang = kernelspec.get("language")
        if isinstance(ks_lang, str) and ks_lang.strip():
            language = ks_lang.strip().lower()
        ks_name = kernelspec.get("display_name")
        if isinstance(ks_name, str) and ks_name.strip():
            kernel_display_name = ks_name.strip()
    elif isinstance(language_info, dict):
        li_name = language_info.get("name")
        if isinstance(li_name, str) and li_name.strip():
            language = li_name.strip().lower()

    labels = render_labels if render_labels is not None else DEFAULT_RENDER_LABELS
    diagnostics: list[Diagnostic] = []
    if size_bytes > MAX_NOTEBOOK_BYTES:
        size_mb = size_bytes / (1024 * 1024)
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="oversized_notebook",
                message=(
                    f"Notebook {rel_display} is {size_mb:.1f} MB "
                    f"(exceeds the 5 MB recommended limit)."
                ),
                path=rel_display,
                hint="Clear heavy cell outputs before committing or move datasets to external files.",
            )
        )

    cells: list[NotebookCell] = []
    aggregated_toc: list[TocEntry] = []
    seen_ids: set[str] = set()
    title: str | None = None

    for idx, raw_cell in enumerate(raw_cells):
        if not isinstance(raw_cell, dict):
            raise DocumentParseError(
                f"Notebook {rel_display} cell #{idx} must be a JSON object."
            )
        cell_type = raw_cell.get("cell_type")
        if cell_type not in {"markdown", "code", "raw"}:
            raise DocumentParseError(
                f"Notebook {rel_display} cell #{idx} has unsupported cell_type {cell_type!r}."
            )

        raw_id = raw_cell.get("id")
        if isinstance(raw_id, str) and raw_id.strip():
            base_id = raw_id.strip()
        else:
            base_id = f"cell-{idx}"
        cell_id = base_id
        suffix = 2
        while cell_id in seen_ids:
            cell_id = f"{base_id}-{suffix}"
            suffix += 1
        seen_ids.add(cell_id)

        source = _join_source(raw_cell.get("source", ""))
        raw_meta = raw_cell.get("metadata")
        cell_meta: dict[str, Any] = dict(raw_meta) if isinstance(raw_meta, dict) else {}
        editable = cell_meta["editable"] if isinstance(cell_meta.get("editable"), bool) else True
        deletable = cell_meta["deletable"] if isinstance(cell_meta.get("deletable"), bool) else True

        raw_exec = raw_cell.get("execution_count")
        exec_count = (
            raw_exec
            if cell_type == "code"
            and isinstance(raw_exec, int)
            and not isinstance(raw_exec, bool)
            else None
        )

        rendered_html = ""
        cell_toc: tuple[TocEntry, ...] = ()
        outputs: tuple[NotebookCellOutput, ...] = ()

        if cell_type == "markdown":
            if title is None:
                h1_match = _H1_RE.search(source)
                if h1_match is not None:
                    title = h1_match.group(1).strip()
            rendered = render_markdown(source, labels=labels)
            rendered_html = rendered.html
            cell_toc = rendered.toc
            aggregated_toc.extend(rendered.toc)
        elif cell_type == "code":
            rendered_html = _highlight_code(source, language)
            outputs = _parse_cell_outputs(raw_cell.get("outputs", []))
        else:
            rendered_html = f'<pre class="sas-nb-raw"><code>{html.escape(source, quote=False)}</code></pre>'

        cells.append(
            NotebookCell(
                id=cell_id,
                cell_type=cell_type,
                source=source,
                execution_count=exec_count,
                editable=editable,
                deletable=deletable,
                metadata=cell_meta,
                rendered_html=rendered_html,
                toc=cell_toc,
                outputs=outputs,
            )
        )

    return NotebookDocument(
        title=title,
        nbformat=4,
        nbformat_minor=nbformat_minor,
        language=language,
        kernel_display_name=kernel_display_name,
        source_sha256=source_sha256,
        size_bytes=size_bytes,
        metadata=metadata,
        cells=tuple(cells),
        toc=tuple(aggregated_toc),
        diagnostics=tuple(diagnostics),
    )
