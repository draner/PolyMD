"""Tests for typed nbformat v4 .ipynb parser and strict HTML/SVG XSS sanitizers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from polymd.markdown import (
    DocumentParseError,
    parse_notebook,
    sanitize_notebook_html,
    sanitize_notebook_svg,
)


def _write_nb(path: Path, payload: dict[str, Any]) -> bytes:
    raw = json.dumps(payload, indent=2).encode("utf-8")
    path.write_bytes(raw)
    return raw


def test_sanitize_notebook_html_strips_xss_and_preserves_safe_markup() -> None:
    dirty = (
        '<div onclick="alert(1)" style="color: red; background: url(javascript:alert(2))">'
        "<p>Hello <strong>world</strong></p>"
        "<script>alert('xss')</script>"
        "<style>body{display:none}</style>"
        '<iframe src="https://evil.example" srcdoc="<script>alert(1)</script>"></iframe>'
        '<object data="evil.swf"></object>'
        '<embed src="evil.swf">'
        '<applet code="Evil.class"></applet>'
        '<form action="/steal"><input name="pw"></form>'
        '<meta http-equiv="refresh" content="0;url=https://evil.example">'
        '<base href="https://evil.example/">'
        '<link rel="stylesheet" href="https://evil.example/a.css">'
        '<a href="javascript:alert(1)">bad-js</a>'
        '<a href="vbscript:msgbox(1)">bad-vbs</a>'
        '<a href="data:text/html,<script>alert(1)</script>">bad-data</a>'
        '<a href="https://example.org/docs">good-link</a>'
        '<img src="data:image/png;base64,iVBORw0KGgo=" onerror="alert(1)" alt="plot">'
        '<img src="data:text/html;base64,PHNjcmlwdD4=" alt="bad-img">'
        "<table><thead><tr><th>A</th></tr></thead><tbody><tr><td>1</td></tr></tbody></table>"
        "</div>"
    )
    clean = sanitize_notebook_html(dirty)
    lowered = clean.lower()

    for forbidden in (
        "<script",
        "<style",
        "<iframe",
        "<object",
        "<embed",
        "<applet",
        "<form",
        "<meta",
        "<base",
        "<link",
        "onclick",
        "onerror",
        "srcdoc",
        "javascript:",
        "vbscript:",
        "data:text/html",
        "url(",
        "alert(",
        "steal",
    ):
        assert forbidden not in lowered, f"Forbidden token leaked in sanitized HTML: {forbidden}"

    assert "<p>Hello <strong>world</strong></p>" in clean
    assert 'href="https://example.org/docs"' in clean
    assert 'src="data:image/png;base64,iVBORw0KGgo="' in clean
    assert "<table>" in clean
    assert "<td>1</td>" in clean
    assert "color: red" in clean


def test_sanitize_notebook_svg_strips_active_payloads_and_preserves_vector_plot() -> None:
    dirty_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50" width="100" height="50" '
        'onload="alert(1)">'
        "<script>alert('svg')</script>"
        "<style>.x{fill:red}</style>"
        "<foreignObject><body><script>alert(2)</script></body></foreignObject>"
        '<defs><clipPath id="c1"><rect x="0" y="0" width="100" height="50"/></clipPath></defs>'
        '<a href="javascript:alert(3)"><text x="10" y="25">bad</text></a>'
        '<animate attributeName="x" from="0" to="10" dur="1s"/>'
        '<path d="M 0 0 L 100 50" stroke="#1e3a8a" fill="none" onclick="evil()"/>'
        "</svg>"
    )
    clean = sanitize_notebook_svg(dirty_svg)
    lowered = clean.lower()

    for forbidden in (
        "<script",
        "<style",
        "foreignobject",
        "<animate",
        "onload",
        "onclick",
        "javascript:",
        "alert(",
    ):
        assert forbidden not in lowered, f"Forbidden token leaked in sanitized SVG: {forbidden}"

    assert 'viewBox="0 0 100 50"' in clean
    assert "<clipPath" in clean
    assert '<path d="M 0 0 L 100 50"' in clean


def test_sanitize_notebook_svg_use_local_refs_images_and_drop_void_tags() -> None:
    dirty_svg = (
        '<svg viewBox="0 0 100 100">'
        '<defs><circle id="dot_1" cx="5" cy="5" r="2"/></defs>'
        '<use href="#dot_1"/>'
        '<use xlink:href="#dot_1"/>'
        '<use href="https://evil.example/sprite.svg#x"/>'
        '<use xlink:href="sprite.svg#x"/>'
        '<use href="//evil.example/x#y"/>'
        '<use href="#bad/slash"/>'
        '<image href="assets/local.png" width="10" height="10"/>'
        '<image xlink:href="data:image/webp;base64,UklGRg==" width="10" height="10"/>'
        '<image href="https://evil.example/tracker.png" width="10" height="10"/>'
        '<image xlink:href="http://evil.example/tracker.png" width="10" height="10"/>'
        '<image href="//evil.example/tracker.png" width="10" height="10"/>'
        '<image href="data:image/gif;base64,R0lGODlhAQABAAAAACw=" width="10" height="10"/>'
        '<meta charset="utf-8">'
        '<link href="https://evil.example/x.css">'
        '<embed src="evil.swf">'
        '<rect x="1" y="2" width="10" height="10"/>'
        "</svg>"
    )
    clean_svg = sanitize_notebook_svg(dirty_svg)
    assert 'href="#dot_1"' in clean_svg
    assert 'xlink:href="#dot_1"' in clean_svg
    assert "sprite.svg" not in clean_svg
    assert "#bad/slash" not in clean_svg
    assert 'href="assets/local.png"' in clean_svg
    assert 'xlink:href="data:image/webp;base64,UklGRg=="' in clean_svg
    assert "tracker.png" not in clean_svg
    assert "data:image/gif" not in clean_svg
    assert "<meta" not in clean_svg.lower()
    assert "<link" not in clean_svg.lower()
    assert "<embed" not in clean_svg.lower()
    assert '<rect x="1" y="2" width="10" height="10"/>' in clean_svg

    dirty_html = (
        '<img src="assets/fig.png" alt="local">'
        '<img src="data:image/jpeg;base64,iVBORw0KGgo=" alt="b64">'
        '<img src="https://evil.example/tracker.png" alt="ext">'
        '<img src="http://evil.example/tracker2.png" alt="ext2">'
        '<img src="//evil.example/tracker3.png" alt="proto-rel">'
        '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" alt="gif">'
        '<a href="https://example.org/docs">ok</a>'
    )
    clean_html = sanitize_notebook_html(dirty_html)
    assert 'src="assets/fig.png"' in clean_html
    assert 'src="data:image/jpeg;base64,iVBORw0KGgo="' in clean_html
    assert "tracker.png" not in clean_html
    assert "tracker2.png" not in clean_html
    assert "tracker3.png" not in clean_html
    assert "data:image/gif" not in clean_html
    assert 'href="https://example.org/docs"' in clean_html


def test_parse_notebook_extracts_cells_metadata_toc_sha256_and_sanitized_outputs(
    tmp_path: Path,
) -> None:
    nb_path = tmp_path / "lab.ipynb"
    raw = _write_nb(
        nb_path,
        {
            "nbformat": 4,
            "nbformat_minor": 5,
            "metadata": {
                "kernelspec": {
                    "name": "python3",
                    "display_name": "Python 3 (Pyodide)",
                    "language": "python",
                }
            },
            "cells": [
                {
                    "id": "intro-cell",
                    "cell_type": "markdown",
                    "metadata": {"editable": False, "deletable": False},
                    "source": [
                        "# Notebook Title\n",
                        "\n",
                        "## Step One\n",
                        "\n",
                        "Formula: $E = mc^2$\n",
                        "\n",
                        "```mermaid\n",
                        "graph TD\n",
                        "  A-->B\n",
                        "```\n",
                    ],
                },
                {
                    "cell_type": "code",
                    "execution_count": 3,
                    "metadata": {"editable": True, "deletable": False},
                    "source": "x = 2 + 2\nx",
                    "outputs": [
                        {"output_type": "stream", "name": "stdout", "text": ["hi\n"]},
                        {
                            "output_type": "execute_result",
                            "execution_count": 3,
                            "data": {
                                "text/plain": ["4"],
                                "text/html": [
                                    "<div><script>alert(1)</script><b>4</b></div>"
                                ],
                                "image/svg+xml": [
                                    '<svg viewBox="0 0 10 10" onload="alert(2)"><rect width="5" height="5"/></svg>'
                                ],
                                "image/png": "iVBORw0KGgo=",
                            },
                        },
                        {
                            "output_type": "error",
                            "ename": "ValueError",
                            "evalue": "boom",
                            "traceback": ["\x1b[31mValueError\x1b[0m: boom"],
                        },
                    ],
                },
                {
                    "id": "intro-cell",  # duplicate ID should be deduplicated deterministically
                    "cell_type": "raw",
                    "metadata": {},
                    "source": "<raw>",
                },
            ],
        },
    )

    doc = parse_notebook(nb_path, tmp_path)
    assert doc.title == "Notebook Title"
    assert doc.nbformat == 4
    assert doc.nbformat_minor == 5
    assert doc.language == "python"
    assert doc.kernel_display_name == "Python 3 (Pyodide)"
    assert doc.source_sha256 == hashlib.sha256(raw).hexdigest()
    assert doc.size_bytes == len(raw)
    assert len(doc.cells) == 3

    c0, c1, c2 = doc.cells
    assert c0.id == "intro-cell"
    assert c0.editable is False
    assert c0.deletable is False
    assert "polymd-mermaid" in c0.rendered_html
    assert "$E = mc^2$" in c0.rendered_html
    assert any(entry.text == "Step One" for entry in doc.toc)

    assert c1.id == "cell-1"
    assert c1.execution_count == 3
    assert c1.editable is True
    assert c1.deletable is False
    assert "highlight" in c1.rendered_html
    assert len(c1.outputs) == 3
    assert c1.outputs[0].output_type == "stream"
    assert c1.outputs[0].text == "hi\n"
    assert c1.outputs[1].html is not None
    assert "<script" not in c1.outputs[1].html.lower()
    assert "<b>4</b>" in c1.outputs[1].html
    assert c1.outputs[1].svg is not None
    assert "onload" not in c1.outputs[1].svg.lower()
    assert c1.outputs[1].image_png == "iVBORw0KGgo="
    assert c1.outputs[2].output_type == "error"
    assert c1.outputs[2].traceback == ("ValueError: boom",)

    assert c2.id != c0.id
    assert c2.cell_type == "raw"
    assert "&lt;raw&gt;" in c2.rendered_html

    # Client JSON payload must also contain only sanitized HTML/SVG.
    payload_cells = doc.to_config_cells()
    res_output = payload_cells[1]["outputs"][1]
    assert "<script" not in res_output["data"]["text/html"].lower()
    assert "onload" not in res_output["data"]["image/svg+xml"].lower()


def test_parse_notebook_rejects_invalid_format_and_warns_when_oversized(
    tmp_path: Path,
) -> None:
    bad_json = tmp_path / "broken.ipynb"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(DocumentParseError):
        parse_notebook(bad_json)

    old_nb = tmp_path / "v3.ipynb"
    _write_nb(old_nb, {"nbformat": 3, "cells": []})
    with pytest.raises(DocumentParseError, match="nbformat"):
        parse_notebook(old_nb)

    bad_cell = tmp_path / "bad_cell.ipynb"
    _write_nb(
        bad_cell,
        {"nbformat": 4, "cells": [{"cell_type": "shell", "source": "ls"}]},
    )
    with pytest.raises(DocumentParseError, match="cell_type"):
        parse_notebook(bad_cell)

    huge_nb = tmp_path / "huge.ipynb"
    _write_nb(
        huge_nb,
        {
            "nbformat": 4,
            "nbformat_minor": 5,
            "metadata": {},
            "cells": [
                {
                    "id": "big",
                    "cell_type": "raw",
                    "metadata": {},
                    "source": "a" * (5 * 1024 * 1024 + 128),
                }
            ],
        },
    )
    huge_doc = parse_notebook(huge_nb)
    assert any(d.severity == "warning" and d.code == "oversized_notebook" for d in huge_doc.diagnostics)
