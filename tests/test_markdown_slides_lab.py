"""Tests for typed ``slides`` (Marp) and ``lab`` Markdown document parsers."""

from __future__ import annotations

from pathlib import Path

import pytest

from polymd.config import PathTraversalError, SlidesConfig
from polymd.markdown import (
    FrontmatterError,
    LabCommand,
    LabDocument,
    LabDownload,
    SlidesDocument,
    TocEntry,
    parse_lab,
    parse_slides,
)


def test_parse_slides_extracts_marp_frontmatter_and_compiled_artifacts(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    slides_dir = course_root / "slides"
    slides_dir.mkdir(parents=True)

    source = slides_dir / "session_01.md"
    html = slides_dir / "session_01.html"
    pdf = slides_dir / "session_01.pdf"

    source.write_text(
        "---\n"
        "marp: true\n"
        "theme: gaia\n"
        "paginate: true\n"
        "size: 16:9\n"
        'header: "CS-101 • Session 1"\n'
        'footer: "Open Engineering Department"\n'
        "backgroundColor: '#ffffff'\n"
        "---\n\n"
        "# Slide 1\n\n---\n\n# Slide 2\n",
        encoding="utf-8",
    )
    html.write_text("<html><body>slides</body></html>", encoding="utf-8")
    pdf.write_bytes(b"%PDF-1.4\n")

    cfg = SlidesConfig(
        source="slides/session_01.md",
        html="slides/session_01.html",
        pdf="slides/session_01.pdf",
    )
    doc = parse_slides(cfg, course_root)

    assert isinstance(doc, SlidesDocument)
    assert doc.source_path == source.resolve()
    assert doc.html_path == html.resolve()
    assert doc.pdf_path == pdf.resolve()
    assert doc.has_source is True
    assert doc.has_html is True
    assert doc.has_pdf is True
    assert doc.marp is True
    assert doc.theme == "gaia"
    assert doc.paginate is True
    assert doc.size == "16:9"
    assert doc.header == "CS-101 • Session 1"
    assert doc.footer == "Open Engineering Department"
    assert doc.metadata["backgroundColor"] == "#ffffff"
    assert doc.diagnostics == ()


def test_parse_slides_only_source_warns_uncompiled_and_handles_crlf_and_minimal_fm(
    tmp_path: Path,
) -> None:
    course_root = tmp_path / "course"
    slides_dir = course_root / "slides"
    slides_dir.mkdir(parents=True)
    source = slides_dir / "deck.md"
    source.write_bytes(b"---\r\nmarp: true\r\n---\r\n\r\n# Hello\r\n")

    doc = parse_slides(SlidesConfig(source="slides/deck.md"), course_root)
    assert doc.source_path == source.resolve()
    assert doc.html_path is None
    assert doc.pdf_path is None
    assert doc.has_source is True
    assert doc.has_html is False
    assert doc.has_pdf is False
    assert doc.marp is True
    assert doc.theme is None
    assert doc.paginate is None
    assert doc.size is None
    assert doc.header is None
    assert doc.footer is None
    assert len(doc.diagnostics) == 1
    assert doc.diagnostics[0].severity == "warning"
    assert doc.diagnostics[0].code == "uncompiled_slides"
    assert doc.diagnostics[0].path == "slides/deck.md"


def test_parse_slides_reports_errors_for_missing_declared_artifacts(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    course_root.mkdir()
    slides_dir = course_root / "slides"
    slides_dir.mkdir()
    (slides_dir / "deck.md").write_text("# No frontmatter\n", encoding="utf-8")

    doc = parse_slides(
        SlidesConfig(
            source="slides/deck.md",
            html="slides/deck.html",
            pdf="slides/deck.pdf",
        ),
        course_root,
    )
    assert doc.has_source is True
    assert doc.has_html is False
    assert doc.has_pdf is False
    assert doc.marp is False
    codes = {(d.severity, d.code, d.path) for d in doc.diagnostics}
    assert ("error", "missing_slide_html", "slides/deck.html") in codes
    assert ("error", "missing_slide_pdf", "slides/deck.pdf") in codes
    assert ("warning", "uncompiled_slides", "slides/deck.md") in codes

    missing_src_doc = parse_slides(SlidesConfig(source="slides/absent.md"), course_root)
    assert missing_src_doc.has_source is False
    assert missing_src_doc.source_path == (course_root / "slides" / "absent.md").resolve()
    assert [(d.severity, d.code) for d in missing_src_doc.diagnostics] == [
        ("error", "missing_slide_source")
    ]


def test_parse_slides_rejects_traversal_and_symlink_escapes(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    course_root.mkdir()
    outside = tmp_path / "secret.md"
    outside.write_text("---\nmarp: true\n---\n# Secret\n", encoding="utf-8")

    # Bypass Pydantic schema validation to prove parse_slides enforces confinement itself.
    traversal_source = SlidesConfig.model_construct(source="../secret.md", html=None, pdf=None)
    traversal_html = SlidesConfig.model_construct(source=None, html="../secret.html", pdf=None)
    traversal_pdf = SlidesConfig.model_construct(source=None, html=None, pdf="/etc/passwd")

    with pytest.raises(PathTraversalError):
        parse_slides(traversal_source, course_root)
    with pytest.raises(PathTraversalError):
        parse_slides(traversal_html, course_root)
    with pytest.raises(PathTraversalError):
        parse_slides(traversal_pdf, course_root)

    slides_dir = course_root / "slides"
    slides_dir.mkdir()
    link = slides_dir / "link.md"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("OS does not permit creating symlinks without elevated privileges")

    with pytest.raises(PathTraversalError):
        parse_slides(SlidesConfig(source="slides/link.md"), course_root)


def test_parse_slides_warns_on_invalid_frontmatter_types_and_raises_on_broken_yaml(
    tmp_path: Path,
) -> None:
    course_root = tmp_path / "course"
    slides_dir = course_root / "slides"
    slides_dir.mkdir(parents=True)
    (slides_dir / "deck.html").write_text("<html></html>", encoding="utf-8")

    bad_types = slides_dir / "bad_types.md"
    bad_types.write_text(
        "---\nmarp: 'yes'\npaginate: 1\ntheme: [a, b]\n---\n# Slide\n",
        encoding="utf-8",
    )
    doc = parse_slides(
        SlidesConfig(source="slides/bad_types.md", html="slides/deck.html"),
        course_root,
    )
    assert doc.marp is False
    assert doc.paginate is None
    assert doc.theme is None
    assert doc.has_html is True
    assert len(doc.diagnostics) == 3
    assert all(
        d.severity == "warning" and d.code == "invalid_frontmatter_field"
        for d in doc.diagnostics
    )

    broken = slides_dir / "broken.md"
    broken.write_text("---\nmarp: [unclosed\n---\n# Slide\n", encoding="utf-8")
    with pytest.raises(FrontmatterError):
        parse_slides(SlidesConfig(source="slides/broken.md"), course_root)


def test_parse_slides_preserves_intentional_integer_size(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    slides_dir = course_root / "slides"
    slides_dir.mkdir(parents=True)
    (slides_dir / "deck.md").write_text("---\nsize: 969\n---\n# Slide\n", encoding="utf-8")
    (slides_dir / "deck.html").write_text("<html></html>", encoding="utf-8")

    doc = parse_slides(
        SlidesConfig(source="slides/deck.md", html="slides/deck.html"),
        course_root,
    )
    assert doc.size == "969"
    assert doc.metadata["size"] == 969
    assert doc.diagnostics == ()


def test_parse_lab_extracts_title_commands_downloads_html_and_toc(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    lab_file = course_root / "labs" / "01_setup.md"
    lab_file.parent.mkdir(parents=True)
    starter_dir = course_root / "starter_kit"
    starter_dir.mkdir()
    (starter_dir / "main.py").write_text("print('hi')\n", encoding="utf-8")
    data_file = course_root / "data" / "sample.json"
    data_file.parent.mkdir()
    data_file.write_text('{"ok": true}\n', encoding="utf-8")

    lab_file.write_text(
        "---\n"
        'title: "Lab 1: CLI & Testing Setup"\n'
        "commands:\n"
        '  - label: "Run compliance tests"\n'
        '    command: "uv run pytest -v"\n'
        '  - label: "Lint and type-check"\n'
        '    command: "uv run ruff check src && uv run mypy src"\n'
        "downloads:\n"
        '  - label: "Starter Kit (ZIP)"\n'
        '    path: "starter_kit"\n'
        "    archive: true\n"
        '  - label: "Sample Dataset (JSON)"\n'
        '    path: "data/sample.json"\n'
        "    archive: false\n"
        "---\n\n"
        "## Objectives\n\n"
        "Set up the environment.\n\n"
        "### Verification\n\n"
        "> [!TIP]\n"
        "> Run all checks before committing.\n",
        encoding="utf-8",
    )

    doc = parse_lab(lab_file, course_root)
    assert isinstance(doc, LabDocument)
    assert doc.title == "Lab 1: CLI & Testing Setup"
    assert doc.commands == (
        LabCommand(label="Run compliance tests", command="uv run pytest -v"),
        LabCommand(
            label="Lint and type-check",
            command="uv run ruff check src && uv run mypy src",
        ),
    )
    assert doc.downloads == (
        LabDownload(
            label="Starter Kit (ZIP)",
            path="starter_kit",
            archive=True,
            resolved_path=starter_dir.resolve(),
            exists=True,
        ),
        LabDownload(
            label="Sample Dataset (JSON)",
            path="data/sample.json",
            archive=False,
            resolved_path=data_file.resolve(),
            exists=True,
        ),
    )
    assert doc.raw_markdown.lstrip().startswith("## Objectives")
    assert 'class="polymd-alert polymd-alert-tip"' in doc.html
    assert doc.toc == (
        TocEntry(level=2, id="objectives", text="Objectives"),
        TocEntry(level=3, id="verification", text="Verification"),
    )
    assert doc.diagnostics == ()


def test_parse_lab_without_frontmatter_and_crlf(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    lab_file = course_root / "labs" / "plain.md"
    lab_file.parent.mkdir(parents=True)
    lab_file.write_bytes(b"## Step 1\r\n\r\nDo something.\r\n")

    doc = parse_lab(Path("labs/plain.md"), course_root)
    assert doc.title is None
    assert doc.commands == ()
    assert doc.downloads == ()
    assert doc.metadata == {}
    assert doc.toc == (TocEntry(level=2, id="step-1", text="Step 1"),)
    assert doc.diagnostics == ()


def test_parse_lab_reports_missing_download_and_malformed_entries(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    lab_file = course_root / "labs" / "bad.md"
    lab_file.parent.mkdir(parents=True)
    present_file = course_root / "data" / "ok.txt"
    present_file.parent.mkdir()
    present_file.write_text("ok", encoding="utf-8")

    lab_file.write_text(
        "---\n"
        "commands:\n"
        "  - not-a-mapping\n"
        '  - label: "Only label"\n'
        '  - label: "Valid"\n'
        '    command: "echo ok"\n'
        "downloads:\n"
        "  - not-a-mapping\n"
        '  - label: "Missing path"\n'
        '  - label: "Default archive"\n'
        '    path: "data/ok.txt"\n'
        '  - label: "Missing file"\n'
        '    path: "data/absent.txt"\n'
        '    archive: "yes"\n'
        "---\n"
        "## Body\n",
        encoding="utf-8",
    )

    doc = parse_lab(lab_file, course_root)
    assert doc.commands == (LabCommand(label="Valid", command="echo ok"),)
    assert doc.downloads == (
        LabDownload(
            label="Default archive",
            path="data/ok.txt",
            archive=False,
            resolved_path=present_file.resolve(),
            exists=True,
        ),
        LabDownload(
            label="Missing file",
            path="data/absent.txt",
            archive=False,
            resolved_path=(course_root / "data" / "absent.txt").resolve(),
            exists=False,
        ),
    )
    codes = [(d.severity, d.code) for d in doc.diagnostics]
    assert codes.count(("warning", "invalid_lab_command")) == 2
    assert codes.count(("warning", "invalid_lab_download")) == 3
    assert ("error", "missing_lab_download") in codes


@pytest.mark.parametrize(
    "bad_path",
    [
        "../outside.txt",
        "subdir/../../outside.txt",
        "/etc/passwd",
        r"C:\Windows\System32\drivers\etc\hosts",
    ],
)
def test_parse_lab_rejects_download_path_traversal(tmp_path: Path, bad_path: str) -> None:
    course_root = tmp_path / "course"
    lab_file = course_root / "labs" / "evil.md"
    lab_file.parent.mkdir(parents=True)
    lab_file.write_text(
        f"---\ndownloads:\n  - label: 'Escape'\n    path: '{bad_path}'\n---\n## Body\n",
        encoding="utf-8",
    )

    with pytest.raises(PathTraversalError):
        parse_lab(lab_file, course_root)


def test_parse_lab_rejects_symlink_download_and_doc_traversal(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    course_root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")

    with pytest.raises(PathTraversalError):
        parse_lab(outside, course_root)

    data_dir = course_root / "data"
    data_dir.mkdir()
    link = data_dir / "leak.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("OS does not permit creating symlinks without elevated privileges")

    lab_file = course_root / "lab.md"
    lab_file.write_text(
        '---\ndownloads:\n  - label: "Leak"\n    path: "data/leak.txt"\n---\n## Body\n',
        encoding="utf-8",
    )
    with pytest.raises(PathTraversalError):
        parse_lab(lab_file, course_root)
