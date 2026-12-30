"""Tests for Base64 standalone Markdown export and course-root path confinement."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

from polymd.config.exceptions import PathTraversalError
from polymd.markdown.exporter import embed_local_images_base64, export_standalone_markdown

_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)
_TINY_SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>'


def test_embed_local_images_base64_inlines_raster_and_svg_images(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    lesson_dir = course_root / "sessions" / "01-intro"
    slides_images = course_root / "slides" / "images"
    lesson_dir.mkdir(parents=True)
    slides_images.mkdir(parents=True)

    (lesson_dir / "diagram.png").write_bytes(_TINY_PNG)
    (slides_images / "arch.svg").write_text(_TINY_SVG, encoding="utf-8")

    md = (
        "![Diagram](diagram.png)\n\n"
        '![Architecture](../../slides/images/arch.svg?v=2#top "System Architecture")\n'
    )
    exported = embed_local_images_base64(md, doc_dir=lesson_dir, course_root=course_root)

    png_b64 = base64.b64encode(_TINY_PNG).decode("ascii")
    svg_b64 = base64.b64encode(_TINY_SVG.encode("utf-8")).decode("ascii")
    assert f"![Diagram](data:image/png;base64,{png_b64})" in exported
    assert (
        f'![Architecture](data:image/svg+xml;base64,{svg_b64} "System Architecture")' in exported
    )


def test_embed_local_images_preserves_external_data_uris_and_code_blocks(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    doc_dir = course_root / "sessions" / "01"
    doc_dir.mkdir(parents=True)
    (doc_dir / "real.png").write_bytes(_TINY_PNG)

    md = (
        "![HTTP](http://example.com/a.png)\n"
        "![HTTPS](https://example.com/b.svg)\n"
        "![Inline](data:image/png;base64,AAAA)\n"
        "![Missing](missing.png)\n"
        "```markdown\n"
        "![Inside Fence](real.png)\n"
        "```\n"
        "Inline `![Inside Code](real.png)` stays raw.\n"
    )
    exported = embed_local_images_base64(md, doc_dir=doc_dir, course_root=course_root)

    assert "![HTTP](http://example.com/a.png)" in exported
    assert "![HTTPS](https://example.com/b.svg)" in exported
    assert "![Inline](data:image/png;base64,AAAA)" in exported
    assert "![Missing](missing.png)" in exported
    assert "![Inside Fence](real.png)" in exported
    assert "![Inside Code](real.png)" in exported


@pytest.mark.parametrize(
    "bad_target",
    [
        "../../../secret.png",
        "../../../../etc/passwd.png",
        "/etc/secret.png",
        r"C:\secret.png",
        "file:///etc/secret.png",
    ],
)
def test_embed_local_images_blocks_path_traversal_outside_course_root(
    tmp_path: Path, bad_target: str
) -> None:
    course_root = tmp_path / "course"
    doc_dir = course_root / "sessions" / "01"
    doc_dir.mkdir(parents=True)
    (tmp_path / "secret.png").write_bytes(_TINY_PNG)

    md = f"![Escape]({bad_target})\n"
    with pytest.raises(PathTraversalError):
        embed_local_images_base64(md, doc_dir=doc_dir, course_root=course_root)


def test_embed_local_images_blocks_symlink_escape_outside_course_root(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    doc_dir = course_root / "sessions" / "01"
    doc_dir.mkdir(parents=True)
    secret = tmp_path / "secret.png"
    secret.write_bytes(_TINY_PNG)
    link = doc_dir / "leak.png"
    try:
        link.symlink_to(secret)
    except OSError as exc:
        pytest.skip(f"OS denied symlink creation: {exc}")

    with pytest.raises(PathTraversalError):
        embed_local_images_base64("![Leak](leak.png)\n", doc_dir=doc_dir, course_root=course_root)


def test_embed_local_images_skips_non_image_extensions_but_confines_them(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    doc_dir = course_root / "sessions"
    doc_dir.mkdir(parents=True)
    (doc_dir / "notes.txt").write_text("not an image", encoding="utf-8")

    md = "![Text](notes.txt)\n"
    assert embed_local_images_base64(md, doc_dir=doc_dir, course_root=course_root) == md


def test_export_standalone_markdown_reads_utf8_and_confines_doc_path(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    doc_dir = course_root / "sessions" / "01"
    doc_dir.mkdir(parents=True)
    img = doc_dir / "fig.svg"
    img.write_text(_TINY_SVG, encoding="utf-8")
    lesson = doc_dir / "lesson.md"
    lesson.write_text("# Leçon 1\n\n![Figure](fig.svg)\n", encoding="utf-8")

    exported_abs = export_standalone_markdown(lesson, course_root)
    exported_rel = export_standalone_markdown(Path("sessions/01/lesson.md"), course_root)

    svg_b64 = base64.b64encode(_TINY_SVG.encode("utf-8")).decode("ascii")
    assert "# Leçon 1" in exported_abs
    assert f"![Figure](data:image/svg+xml;base64,{svg_b64})" in exported_abs
    assert exported_rel == exported_abs

    outside = tmp_path / "outside.md"
    outside.write_text("# Secret", encoding="utf-8")
    with pytest.raises(PathTraversalError):
        export_standalone_markdown(outside, course_root)
    with pytest.raises(PathTraversalError):
        export_standalone_markdown(Path("../outside.md"), course_root)
