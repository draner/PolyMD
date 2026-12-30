"""Tests for Markdown rendering, callouts, Mermaid, KaTeX, Pygments, and TOC."""

from __future__ import annotations

import pytest

from polymd.markdown.renderer import (
    RenderedMarkdown,
    TocEntry,
    normalize_symbols,
    render_markdown,
)


def test_normalize_symbols_cleans_unicode_spaces_and_zero_width_outside_code() -> None:
    src = (
        "Hello\u00a0world\u202f!\u200b\r\n"
        "Inline `keep\u00a0nbsp\u200b` here.\r\n"
        "```python\r\n"
        's = "keep\u00a0inside\u200b"\r\n'
        "```\r\n"
    )
    normalized = normalize_symbols(src)
    assert "Hello world !" in normalized
    assert "\u200b" not in normalized.split("\n")[0]
    assert "`keep\u00a0nbsp\u200b`" in normalized
    assert 's = "keep\u00a0inside\u200b"' in normalized
    assert "\r" not in normalized


@pytest.mark.parametrize(
    ("marker", "kind", "default_title"),
    [
        ("NOTE", "note", "Note"),
        ("TIP", "tip", "Tip"),
        ("IMPORTANT", "important", "Important"),
        ("WARNING", "warning", "Warning"),
        ("CAUTION", "caution", "Caution"),
    ],
)
def test_render_github_callouts_default_titles(
    marker: str, kind: str, default_title: str
) -> None:
    md = f"> [!{marker}]\n> Body with **bold** and `code`.\n"
    rendered = render_markdown(md)
    assert isinstance(rendered, RenderedMarkdown)
    assert f'class="polymd-alert polymd-alert-{kind}"' in rendered.html
    assert 'role="note"' in rendered.html
    assert default_title in rendered.html
    assert "<strong>bold</strong>" in rendered.html
    assert "<code>code</code>" in rendered.html


def test_render_github_callout_custom_title_is_escaped() -> None:
    md = "> [!WARNING] Watch out <script>alert(1)</script>\n> - Item 1\n> - Item 2\n"
    rendered = render_markdown(md)
    assert 'class="polymd-alert polymd-alert-warning"' in rendered.html
    assert "Watch out &lt;script&gt;alert(1)&lt;/script&gt;" in rendered.html
    assert "<script>" not in rendered.html
    assert "<li>Item 1</li>" in rendered.html
    assert "<li>Item 2</li>" in rendered.html


def test_render_mermaid_block_emits_escaped_placeholder_without_pygments() -> None:
    md = (
        "```mermaid\n"
        'flowchart TD\n'
        '    A["Start <beta> & more"] --> B["End"]\n'
        "```\n"
    )
    rendered = render_markdown(md)
    assert '<div class="polymd-mermaid" role="img" aria-label="Diagram">' in rendered.html
    assert '<pre class="mermaid">' in rendered.html
    assert "Start &lt;beta&gt; &amp; more" in rendered.html
    assert "highlight" not in rendered.html
    assert "polymd-copy-btn" not in rendered.html


def test_render_preserves_inline_and_display_katex_math() -> None:
    md = (
        "Inline dollar: $x_1 + y_2 = \\frac{a_i}{b_j}$ and paren: \\(\\alpha_k < \\beta_k\\).\n\n"
        "Display dollar:\n\n"
        "$$\n\\sum_{i=1}^{n} x_i^2 \\leq C \\\\\n\\text{if } a < b & c > d\n$$\n\n"
        "Display bracket:\n\n"
        "\\[\n\\nabla_\\theta J(\\theta)\n\\]\n\n"
        "Currency should stay plain: costs $5 and $10 today.\n"
    )
    rendered = render_markdown(md)
    assert "$x_1 + y_2 = \\frac{a_i}{b_j}$" in rendered.html
    assert "\\(\\alpha_k &lt; \\beta_k\\)" in rendered.html
    assert "\\sum_{i=1}^{n} x_i^2 \\leq C \\\\" in rendered.html
    assert "a &lt; b &amp; c &gt; d" in rendered.html
    assert "\\nabla_\\theta J(\\theta)" in rendered.html
    assert "<em>" not in rendered.html
    assert "costs $5 and $10 today." in rendered.html


def test_render_code_blocks_with_pygments_and_copy_button() -> None:
    md = '```python\ndef greet(name: str) -> str:\n    return f"hi {name}"\n```\n'
    rendered = render_markdown(md)
    assert "polymd-code-block" in rendered.html
    assert 'data-language="python"' in rendered.html
    assert "polymd-copy-btn" in rendered.html
    assert 'type="button"' in rendered.html
    assert "aria-label=" in rendered.html
    assert "highlight" in rendered.html
    assert "greet" in rendered.html
    assert "<span" in rendered.html


def test_render_does_not_interpret_math_or_alerts_inside_code_blocks() -> None:
    md = (
        "Inline `$x_1$` and `> [!NOTE]`.\n\n"
        "````markdown\n"
        "> [!WARNING] Not an alert\n"
        "```mermaid\n"
        "flowchart LR\n"
        "    A --> B\n"
        "```\n"
        "$$a_1 + b_2$$\n"
        "````\n"
    )
    rendered = render_markdown(md)
    assert "polymd-alert" not in rendered.html
    assert "polymd-mermaid" not in rendered.html
    assert "$x_1$" in rendered.html
    assert "polymd-code-block" in rendered.html


def test_render_gfm_tables_and_task_lists() -> None:
    md = (
        "| Col A | Col B |\n"
        "| --- | --- |\n"
        "| 1 | 2 |\n\n"
        "- [x] Done task\n"
        "- [ ] Open task\n"
    )
    rendered = render_markdown(md)
    assert "<table>" in rendered.html
    assert "<th>Col A</th>" in rendered.html
    assert "<td>2</td>" in rendered.html
    assert 'type="checkbox"' in rendered.html
    assert "checked" in rendered.html
    assert "disabled" in rendered.html
    assert "Done task" in rendered.html
    assert "Open task" in rendered.html


def test_render_extracts_unique_h2_h3_toc_entries_with_anchors() -> None:
    md = (
        "# Document Title\n\n"
        "## Overview\n\n"
        "### Architecture & Design\n\n"
        "## Overview\n\n"
        "#### Ignored H4\n\n"
        "### Étapes clés\n"
    )
    rendered = render_markdown(md)
    assert rendered.toc == (
        TocEntry(level=2, id="overview", text="Overview"),
        TocEntry(level=3, id="architecture-design", text="Architecture & Design"),
        TocEntry(level=2, id="overview-2", text="Overview"),
        TocEntry(level=3, id="etapes-cles", text="Étapes clés"),
    )
    assert '<h2 id="overview">Overview</h2>' in rendered.html
    assert '<h3 id="architecture-design">Architecture &amp; Design</h3>' in rendered.html
    assert '<h2 id="overview-2">Overview</h2>' in rendered.html
    assert '<h3 id="etapes-cles">Étapes clés</h3>' in rendered.html
    assert "<h4 id=" not in rendered.html


def test_render_does_not_nest_block_elements_inside_paragraphs() -> None:
    md = "Before.\n\n> [!NOTE]\n> Inside.\n\n```python\nx = 1\n```\n\n```mermaid\ngraph TD\n    A-->B\n```\n\nAfter.\n"
    rendered = render_markdown(md)
    assert "<p><div" not in rendered.html
    assert "</div></p>" not in rendered.html
    assert "<p>Before.</p>" in rendered.html
    assert "<p>After.</p>" in rendered.html


def test_render_handles_crlf_input() -> None:
    md = "## Section\r\n\r\n> [!TIP] Quick\r\n> Use `uv`.\r\n"
    rendered = render_markdown(md)
    assert rendered.toc == (TocEntry(level=2, id="section", text="Section"),)
    assert 'class="polymd-alert polymd-alert-tip"' in rendered.html


def test_render_supports_localized_labels_and_data_copied_label() -> None:
    from polymd.markdown.renderer import RenderLabels

    fr_labels = RenderLabels(
        copy="Copier",
        copied="Copié",
        copy_code="Copier l'extrait de code",
        diagram="Diagramme",
        alert_titles={
            "note": "Note",
            "tip": "Astuce",
            "important": "Important",
            "warning": "Avertissement",
            "caution": "Prudence",
        },
    )
    md = (
        "> [!WARNING]\n> Attention.\n\n"
        "```python\nx = 1\n```\n\n"
        "```mermaid\ngraph LR\n    A-->B\n```\n"
    )
    rendered = render_markdown(md, labels=fr_labels)
    assert '<p class="polymd-alert-title">Avertissement</p>' in rendered.html
    assert 'aria-label="Copier l&#x27;extrait de code"' in rendered.html or (
        'aria-label="Copier l\'extrait de code"' in rendered.html
    )
    assert 'data-copied-label="Copié"' in rendered.html
    assert ">Copier</button>" in rendered.html
    assert 'aria-label="Diagramme"' in rendered.html
