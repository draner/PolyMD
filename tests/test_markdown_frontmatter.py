"""Tests for YAML frontmatter splitting and error handling."""

from __future__ import annotations

import pytest

from polymd.markdown.exceptions import FrontmatterError, MarkdownError
from polymd.markdown.frontmatter import ParsedFrontmatter, split_frontmatter


def test_split_frontmatter_returns_empty_metadata_when_absent() -> None:
    text = "# Heading\n\nSome body text.\n"
    result = split_frontmatter(text)
    assert isinstance(result, ParsedFrontmatter)
    assert result.metadata == {}
    assert result.body == "# Heading\n\nSome body text.\n"


def test_split_frontmatter_parses_yaml_mapping_and_body() -> None:
    text = '---\ntitle: "Intro Lesson"\nduration: "2h"\n---\n# Intro\n\nHello.\n'
    result = split_frontmatter(text, source="lesson.md")
    assert result.metadata == {"title": "Intro Lesson", "duration": "2h"}
    assert result.body == "# Intro\n\nHello.\n"


def test_split_frontmatter_normalizes_crlf_and_cr() -> None:
    crlf_text = "---\r\ntitle: CRLF\r\n---\r\nLine 1\r\nLine 2\r\n"
    res_crlf = split_frontmatter(crlf_text)
    assert res_crlf.metadata == {"title": "CRLF"}
    assert res_crlf.body == "Line 1\nLine 2\n"

    cr_text = "---\rtitle: CR\r---\rBody\r"
    res_cr = split_frontmatter(cr_text)
    assert res_cr.metadata == {"title": "CR"}
    assert res_cr.body == "Body\n"


def test_split_frontmatter_empty_block_returns_empty_dict() -> None:
    text = "---\n---\n# Body\n"
    result = split_frontmatter(text)
    assert result.metadata == {}
    assert result.body == "# Body\n"


def test_split_frontmatter_ignores_thematic_break_in_body() -> None:
    text = "# Title\n\n---\n\nAfter rule.\n"
    result = split_frontmatter(text)
    assert result.metadata == {}
    assert result.body == text


def test_split_frontmatter_raises_on_unclosed_delimiter() -> None:
    text = "---\ntitle: Unclosed\n# Body without closing\n"
    with pytest.raises(FrontmatterError, match="unclosed"):
        split_frontmatter(text, source="broken.md")


def test_split_frontmatter_raises_on_invalid_yaml() -> None:
    text = "---\ntitle: [unterminated\n---\n# Body\n"
    with pytest.raises(FrontmatterError) as exc_info:
        split_frontmatter(text, source="bad.md")
    assert isinstance(exc_info.value, MarkdownError)
    assert "bad.md" in str(exc_info.value)


@pytest.mark.parametrize(
    "raw_yaml",
    [
        "- item1\n- item2\n",
        "just a string\n",
        "42\n",
    ],
)
def test_split_frontmatter_raises_on_non_mapping_root(raw_yaml: str) -> None:
    text = f"---\n{raw_yaml}---\n# Body\n"
    with pytest.raises(FrontmatterError, match="mapping"):
        split_frontmatter(text, source="list.md")


def test_split_frontmatter_uses_safe_load_blocking_python_tags() -> None:
    text = "---\nexploit: !!python/object/apply:os.system ['echo hi']\n---\nBody\n"
    with pytest.raises(FrontmatterError):
        split_frontmatter(text, source="unsafe.md")


def test_split_frontmatter_handles_utf8_bom_and_closing_at_eof() -> None:
    text = "\ufeff---\ntitle: BOM\n---"
    result = split_frontmatter(text)
    assert result.metadata == {"title": "BOM"}
    assert result.body == ""
