"""Tests for typed collection parser and multi-field accent-folded search."""

from __future__ import annotations

from pathlib import Path

import pytest

from polymd.config.exceptions import PathTraversalError
from polymd.markdown import (
    CollectionDocument,
    CollectionItem,
    DocumentParseError,
    FrontmatterError,
    parse_collection,
    search_collection,
)


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_parse_collection_loads_items_excludes_readme_and_normalizes_fields(
    tmp_path: Path,
) -> None:
    course_root = tmp_path / "course"
    col_dir = course_root / "resources" / "catalog"
    _write(col_dir / "README.md", "# Catalog Overview\n\nThis file must be excluded.\n")
    _write(
        col_dir / "notes.txt",
        "Ignored non-markdown file.\n",
    )
    _write(
        col_dir / "cs-101.md",
        "---\n"
        'id: " CS-101 "\n'
        'title: "Algorithms and Data Structures"\n'
        'category: "core"\n'
        'tags: ["algorithms", "python", "complexity", "python"]\n'
        'summary: "Foundational algorithmic analysis."\n'
        "metadata:\n"
        '  semester: "S1"\n'
        "  credits: 6\n"
        '  instructor: "Dr. Élodie Martin"\n'
        "---\n\n"
        "## Course Description\n\n"
        "Study graphs, trees, and dynamic programming.\n",
    )
    _write(
        col_dir / "ai-202.md",
        "---\n"
        'id: "AI-202"\n'
        'title: "Réseaux de Neurones"\n'
        'category: "elective"\n'
        'tags: ["ml", "python"]\n'
        'summary: "Deep learning foundations."\n'
        "---\n\n"
        "Backpropagation and optimization.\n",
    )

    doc = parse_collection(col_dir, course_root)
    assert isinstance(doc, CollectionDocument)
    assert len(doc.items) == 2
    assert doc.diagnostics == ()
    assert doc.categories == ("core", "elective")
    assert doc.tags == ("algorithms", "complexity", "ml", "python")

    ai_item, cs_item = doc.items
    assert isinstance(cs_item, CollectionItem)
    assert cs_item.id == "CS-101"
    assert cs_item.title == "Algorithms and Data Structures"
    assert cs_item.category == "core"
    assert cs_item.tags == ("algorithms", "python", "complexity")
    assert cs_item.summary == "Foundational algorithmic analysis."
    assert cs_item.metadata == {
        "semester": "S1",
        "credits": "6",
        "instructor": "Dr. Élodie Martin",
    }
    assert cs_item.filename == "cs-101.md"
    assert cs_item.rel_path == "resources/catalog/cs-101.md"
    assert "## Course Description" in cs_item.raw_markdown
    assert '<h2 id="course-description">Course Description</h2>' in cs_item.html
    assert ai_item.id == "AI-202"


def test_parse_collection_fallbacks_warn_when_non_strict_and_error_when_strict(
    tmp_path: Path,
) -> None:
    course_root = tmp_path / "course"
    col_dir = course_root / "catalog"
    _write(col_dir / "plain-note.md", "# Plain Note\n\nNo frontmatter here.\n")
    _write(
        col_dir / "partial-item.md",
        "---\ntitle: \"Only Title\"\ntags: not-a-list\nmetadata: not-a-dict\n---\nBody.\n",
    )

    non_strict = parse_collection(col_dir, course_root, strict=False)
    assert [item.id for item in non_strict.items] == ["partial-item", "plain-note"]
    assert [item.title for item in non_strict.items] == ["Only Title", "plain-note"]
    severities = [d.severity for d in non_strict.diagnostics]
    assert severities and all(s == "warning" for s in severities)
    codes = {d.code for d in non_strict.diagnostics}
    assert {"missing_collection_id", "missing_collection_title", "invalid_frontmatter_field"} <= codes

    strict = parse_collection(col_dir, course_root, strict=True)
    missing_diags = [
        d for d in strict.diagnostics if d.code in {"missing_collection_id", "missing_collection_title"}
    ]
    assert len(missing_diags) == 3
    assert all(d.severity == "error" for d in missing_diags)


def test_parse_collection_rejects_traversal_missing_dir_file_and_bad_yaml(
    tmp_path: Path,
) -> None:
    course_root = tmp_path / "course"
    course_root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    _write(outside / "secret.md", "# Secret\n")

    with pytest.raises(PathTraversalError):
        parse_collection(outside, course_root)
    with pytest.raises(PathTraversalError):
        parse_collection(Path("../outside"), course_root)
    with pytest.raises(FileNotFoundError):
        parse_collection(Path("missing-dir"), course_root)

    single_file = _write(course_root / "not_a_dir.md", "# File\n")
    with pytest.raises(DocumentParseError):
        parse_collection(single_file, course_root)

    bad_dir = course_root / "bad_col"
    _write(bad_dir / "broken.md", "---\nid: [unclosed\n---\nBody.\n")
    with pytest.raises(FrontmatterError):
        parse_collection(bad_dir, course_root)


def test_parse_collection_excludes_case_insensitive_readme_and_subdirs(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    col_dir = course_root / "items"
    _write(col_dir / "readme.md", "# Lowercase README\n")
    _write(col_dir / "nested" / "ignored.md", "---\nid: N1\ntitle: Nested\n---\nBody.\n")
    _write(col_dir / "valid.md", "---\nid: V1\ntitle: Valid\n---\nBody.\n")

    doc = parse_collection(col_dir, course_root)
    assert [item.id for item in doc.items] == ["V1"]
    assert doc.diagnostics == ()


def test_search_collection_matches_accent_folded_fields_and_filters(tmp_path: Path) -> None:
    course_root = tmp_path / "course"
    col_dir = course_root / "catalog"
    _write(
        col_dir / "item1.md",
        "---\n"
        'id: "CS-101"\n'
        'title: "Architectures Parallèles"\n'
        'category: "Core"\n'
        'tags: ["Systèmes", "GPU"]\n'
        'summary: "Introduction au calcul distribué."\n'
        "metadata:\n"
        '  instructor: "Élodie Lefèvre"\n'
        "---\n\n"
        "On étudie la synchronisation et la mémoire partagée.\n",
    )
    _write(
        col_dir / "item2.md",
        "---\n"
        'id: "DS-204"\n'
        'title: "Sécurité des Réseaux"\n'
        'category: "Elective"\n'
        'tags: ["Réseau", "Crypto"]\n'
        'summary: "Protocoles TLS et authentification."\n'
        "metadata:\n"
        '  instructor: "Marc Dubois"\n'
        "---\n\n"
        "Analyse de certificats X.509 et pare-feux.\n",
    )

    doc = parse_collection(col_dir, course_root)

    # Empty query returns all items
    assert [i.id for i in search_collection(doc)] == ["CS-101", "DS-204"]

    # Accent-folded matching across title, metadata, summary, tags, category, id, body
    assert [i.id for i in search_collection(doc, "paralleles")] == ["CS-101"]
    assert [i.id for i in search_collection(doc, "elodie lefevre")] == ["CS-101"]
    assert [i.id for i in search_collection(doc, "distribue")] == ["CS-101"]
    assert [i.id for i in search_collection(doc, "systemes")] == ["CS-101"]
    assert [i.id for i in search_collection(doc, "memoire partagee")] == ["CS-101"]
    assert [i.id for i in search_collection(doc, "cs-101")] == ["CS-101"]
    assert [i.id for i in search_collection(doc, "elective")] == ["DS-204"]
    assert [i.id for i in search_collection(doc, "reseaux certificats")] == ["DS-204"]

    # Multi-token query requires all tokens
    assert search_collection(doc, "paralleles certificats") == []

    # Exact (trimmed, case-insensitive) category and tag filters combined with query
    assert [i.id for i in search_collection(doc, category="  core  ")] == ["CS-101"]
    assert [i.id for i in search_collection(doc, tag=" gpu ")] == ["CS-101"]
    assert [i.id for i in search_collection(doc, tag="réseau")] == ["DS-204"]
    assert [
        i.id
        for i in search_collection(doc, "certificats", category="elective", tag="crypto")
    ] == ["DS-204"]
    assert search_collection(doc, "certificats", category="core") == []
    # Exact tag filter must not substring-match
    assert search_collection(doc, tag="cryp") == []
    assert search_collection(doc, category="cor") == []


