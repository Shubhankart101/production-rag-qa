"""Parsing and filesystem-safety tests for fs_tools."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fs_tools import (
    list_document_files,
    load_company_documents,
    load_manifest,
    parse_frontmatter,
    parse_markdown_blocks,
    parse_txt_blocks,
    resolve_safe_path,
)


class TestResolveSafePath:
    def test_relative_path_inside_root_is_allowed(self, tmp_path: Path) -> None:
        (tmp_path / "a.md").write_text("x", encoding="utf-8")
        assert resolve_safe_path(tmp_path, "a.md") == (tmp_path / "a.md").resolve()

    def test_parent_traversal_is_blocked(self, tmp_path: Path) -> None:
        with pytest.raises(PermissionError):
            resolve_safe_path(tmp_path, "../x.txt")

    def test_nested_traversal_is_blocked(self, tmp_path: Path) -> None:
        with pytest.raises(PermissionError):
            resolve_safe_path(tmp_path, "sub/../../x.txt")

    def test_absolute_path_outside_root_is_blocked(self, tmp_path: Path) -> None:
        outside = tmp_path.parent / "outside.txt"
        with pytest.raises(PermissionError):
            resolve_safe_path(tmp_path, outside)

    def test_absolute_path_inside_root_is_allowed(self, tmp_path: Path) -> None:
        inside = tmp_path / "ok.txt"
        assert resolve_safe_path(tmp_path, inside) == inside.resolve()


class TestListDocumentFiles:
    def test_missing_directory_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            list_document_files(tmp_path / "nope")

    def test_only_supported_extensions_are_listed_sorted(self, tmp_path: Path) -> None:
        for name in ("b.md", "a.txt", "c.exe", "d.json", "e.png"):
            (tmp_path / name).write_text("x", encoding="utf-8")
        names = [p.name for p in list_document_files(tmp_path)]
        assert names == ["a.txt", "b.md"]

    def test_recurses_into_subdirectories(self, tmp_path: Path) -> None:
        (tmp_path / "sub").mkdir()
        (tmp_path / "sub" / "n.md").write_text("x", encoding="utf-8")
        assert [p.name for p in list_document_files(tmp_path)] == ["n.md"]


class TestFrontmatter:
    def test_parses_yaml_and_strips_it_from_body(self) -> None:
        meta, body = parse_frontmatter("---\nsensitivity: public\nallowed_roles: [employee]\n---\n# T\ntext")
        assert meta == {"sensitivity": "public", "allowed_roles": ["employee"]}
        assert body.startswith("# T")

    def test_no_frontmatter_returns_text_unchanged(self) -> None:
        meta, body = parse_frontmatter("# Just a heading\n")
        assert meta == {}
        assert body == "# Just a heading\n"

    def test_unterminated_frontmatter_is_ignored(self) -> None:
        text = "---\nkey: value\nno closing marker"
        meta, body = parse_frontmatter(text)
        assert meta == {}
        assert body == text

    def test_non_mapping_frontmatter_yields_empty_meta(self) -> None:
        meta, _ = parse_frontmatter("---\n- a\n- b\n---\nbody")
        assert meta == {}


class TestMarkdownBlocks:
    def test_headings_paragraphs_and_tables_are_separated(self) -> None:
        text = "# Title\n\n## Meals\n\nLimit is $75.\n\n| A | B |\n| - | - |\n| 1 | 2 |\n"
        blocks = parse_markdown_blocks(text)
        assert [b.kind for b in blocks] == ["heading", "heading", "paragraph", "table"]
        assert [b.level for b in blocks if b.kind == "heading"] == [1, 2]

    def test_table_stays_one_block(self) -> None:
        text = "| A | B |\n| - | - |\n| 1 | 2 |\n| 3 | 4 |\n"
        blocks = parse_markdown_blocks(text)
        assert len(blocks) == 1
        assert blocks[0].text.count("\n") == 3

    def test_consecutive_lines_form_one_paragraph(self) -> None:
        blocks = parse_markdown_blocks("line one\nline two\n\nsecond")
        assert [b.kind for b in blocks] == ["paragraph", "paragraph"]
        assert "line one\nline two" == blocks[0].text

    def test_empty_input_has_no_blocks(self) -> None:
        assert parse_markdown_blocks("") == []


class TestTxtBlocks:
    def test_setext_headings(self) -> None:
        blocks = parse_txt_blocks("Title\n=====\n\nSection\n-------\n\nBody text here.")
        headings = [(b.text, b.level) for b in blocks if b.kind == "heading"]
        assert headings == [("Title", 1), ("Section", 2)]
        assert any(b.kind == "paragraph" and "Body text" in b.text for b in blocks)


class TestManifestAndLoading:
    def test_manifest_is_indexed_by_filename_and_skips_bad_entries(self, tmp_path: Path) -> None:
        manifest = [{"filename": "a.md", "sensitivity": "public"}, {"no_filename": 1}, "junk"]
        (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        assert set(load_manifest(tmp_path)) == {"a.md"}

    def test_no_manifest_gives_empty_mapping(self, tmp_path: Path) -> None:
        assert load_manifest(tmp_path) == {}

    def test_manifest_overrides_frontmatter(self, tmp_path: Path) -> None:
        (tmp_path / "doc.md").write_text("---\nsensitivity: public\n---\n# Doc\nbody", encoding="utf-8")
        (tmp_path / "manifest.json").write_text(
            json.dumps([{"filename": "doc.md", "sensitivity": "restricted", "allowed_roles": ["exec"]}]),
            encoding="utf-8",
        )
        [doc] = load_company_documents(tmp_path)
        assert doc.metadata["sensitivity"] == "restricted"
        assert doc.doc_id == "doc"
        assert doc.title == "Doc"

    def test_explicit_doc_id_and_title_win(self, tmp_path: Path) -> None:
        (tmp_path / "x.md").write_text("---\ndoc_id: custom\ntitle: Custom Title\n---\n# Heading\n", encoding="utf-8")
        [doc] = load_company_documents(tmp_path)
        assert (doc.doc_id, doc.title) == ("custom", "Custom Title")

    def test_real_corpus_loads_all_formats(self, docs_dir: Path) -> None:
        docs = load_company_documents(docs_dir)
        formats = {d.doc_format for d in docs}
        assert {"md", "pdf", "docx"} <= formats
        assert len(docs) >= 20
        assert len({d.doc_id for d in docs}) == len(docs), "doc_ids must be unique"
        assert all(d.blocks for d in docs), "every document should yield at least one block"
