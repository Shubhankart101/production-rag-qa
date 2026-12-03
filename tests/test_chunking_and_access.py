"""Chunking and access-metadata normalisation tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from fs_tools import DocumentBlock, LoadedDocument
from rag_pipeline import (
    _split_oversized_table,
    chunk_document_fixed,
    chunk_document_structural,
    resolve_access_metadata,
    tokenize_for_bm25,
)


def make_doc(blocks: list[DocumentBlock], **meta: object) -> LoadedDocument:
    metadata = {"sensitivity": "internal", "allowed_roles": ["employee"], **meta}
    return LoadedDocument(
        doc_id="d1",
        title="Doc One",
        file_path=Path("d1.md"),
        doc_format="md",
        raw_text="\n".join(b.text for b in blocks),
        blocks=blocks,
        metadata=metadata,
    )


def H(text: str, level: int) -> DocumentBlock:
    return DocumentBlock(kind="heading", text=text, level=level)


def P(text: str) -> DocumentBlock:
    return DocumentBlock(kind="paragraph", text=text)


def T(text: str) -> DocumentBlock:
    return DocumentBlock(kind="table", text=text)


class TestAccessMetadata:
    @pytest.mark.parametrize(
        "meta",
        [
            {},
            {"sensitivity": "public"},
            {"allowed_roles": ["employee"]},
            {"sensitivity": "bogus", "allowed_roles": ["employee"]},
            {"sensitivity": "public", "allowed_roles": []},
            {"sensitivity": "public", "allowed_roles": "  ,  "},
        ],
    )
    def test_incomplete_or_invalid_rules_fail_closed(self, meta: dict[str, object]) -> None:
        doc = make_doc([P("x")])
        doc.metadata = meta
        resolved = resolve_access_metadata(doc)
        assert resolved["sensitivity"] == "restricted"
        assert resolved["allowed_roles"] == ["exec"]
        assert resolved["access_defaulted"] is True

    def test_roles_are_normalised_lowercased_deduped_sorted(self) -> None:
        doc = make_doc([P("x")], allowed_roles="HR, Exec, hr")
        resolved = resolve_access_metadata(doc)
        assert resolved["allowed_roles"] == ["exec", "hr"]
        assert resolved["access_defaulted"] is False

    def test_sensitivity_is_case_insensitive(self) -> None:
        doc = make_doc([P("x")], sensitivity="CONFIDENTIAL")
        assert resolve_access_metadata(doc)["sensitivity"] == "confidential"

    def test_defaults_for_optional_fields(self) -> None:
        resolved = resolve_access_metadata(make_doc([P("x")]))
        assert resolved["department"] == "General"
        assert resolved["last_updated"] == "1970-01-01"


class TestStructuralChunking:
    def test_each_section_becomes_its_own_chunk_with_heading_path(self) -> None:
        doc = make_doc([H("Doc One", 1), H("Meals", 2), P("Limit $75."), H("Lodging", 2), P("Limit $250.")])
        chunks = chunk_document_structural(doc)
        paths = [c.heading_path for c in chunks]
        assert "Doc One > Meals" in paths or "Meals" in paths
        assert any("Limit $75." in c.excerpt for c in chunks)
        meals = next(c for c in chunks if "$75" in c.excerpt)
        lodging = next(c for c in chunks if "$250" in c.excerpt)
        assert meals.chunk_id != lodging.chunk_id
        assert "$250" not in meals.excerpt

    def test_nested_headings_extend_path_and_pop_on_sibling(self) -> None:
        doc = make_doc([H("Top", 1), H("A", 2), H("A1", 3), P("deep"), H("B", 2), P("sibling")])
        chunks = chunk_document_structural(doc)
        deep = next(c for c in chunks if "deep" in c.excerpt)
        sibling = next(c for c in chunks if "sibling" in c.excerpt)
        assert deep.heading_path.endswith("A > A1")
        assert "A1" not in sibling.heading_path
        assert sibling.heading_path.endswith("B")

    def test_table_is_never_split_below_limit(self) -> None:
        table = "| A | B |\n| --- | --- |\n| 1 | 2 |\n| 3 | 4 |"
        doc = make_doc([H("T", 1), P("intro"), T(table)])
        chunks = chunk_document_structural(doc)
        assert any(table in c.excerpt for c in chunks)

    def test_oversized_table_splits_on_rows_and_repeats_header(self) -> None:
        rows = "\n".join(f"| row{i} | {'x' * 40} |" for i in range(40))
        table = f"| Name | Value |\n| --- | --- |\n{rows}"
        parts = _split_oversized_table(table, max_chars=400)
        assert len(parts) > 1
        for part in parts:
            assert part.startswith("| Name | Value |")
            assert "| --- | --- |" in part
        joined = "\n".join(parts)
        assert all(f"| row{i} |" in joined for i in range(40)), "no row may be lost"

    def test_small_table_is_not_split(self) -> None:
        table = "| A |\n| - |\n| 1 |"
        assert _split_oversized_table(table, max_chars=900) == [table]

    def test_chunks_inherit_access_metadata(self) -> None:
        doc = make_doc([H("T", 1), P("text")], sensitivity="confidential", allowed_roles=["hr"], department="HR")
        for chunk in chunk_document_structural(doc):
            assert chunk.sensitivity == "confidential"
            assert chunk.allowed_roles == ["hr"]
            assert chunk.department == "HR"
            assert chunk.doc_id == "d1"
            assert chunk.chunk_id.startswith("d1:")

    def test_chunk_ids_are_unique_within_document(self) -> None:
        blocks = [H("T", 1)] + [P(f"paragraph {i} " + "w " * 200) for i in range(10)]
        ids = [c.chunk_id for c in chunk_document_structural(make_doc(blocks), max_chunk_chars=300)]
        assert len(ids) == len(set(ids)) > 1

    def test_document_without_blocks_yields_no_chunks(self) -> None:
        assert chunk_document_structural(make_doc([])) == []


class TestFixedChunking:
    def test_windows_overlap_and_cover_text(self) -> None:
        text = " ".join(f"w{i}" for i in range(200))
        doc = make_doc([P(text)])
        chunks = chunk_document_fixed(doc, chunk_size=50, overlap=10)
        assert len(chunks) > 1
        assert all(c.heading_path == "fixed_window" for c in chunks)
        combined = " ".join(c.excerpt for c in chunks)
        assert "w0" in combined and "w199" in combined

    def test_fixed_chunks_keep_access_metadata(self) -> None:
        doc = make_doc([P("word " * 300)], sensitivity="restricted", allowed_roles=["exec"])
        assert all(c.allowed_roles == ["exec"] for c in chunk_document_fixed(doc, chunk_size=40, overlap=5))


class TestBm25Tokenizer:
    def test_hyphenated_ids_keep_whole_and_parts(self) -> None:
        tokens = tokenize_for_bm25("Escalate SEV-1 incidents")
        assert "sev-1" in tokens
        assert "sev" in tokens and "1" in tokens

    def test_versions_and_numbers_survive(self) -> None:
        tokens = tokenize_for_bm25("Policy v2.3 limit $75")
        assert "v2.3" in tokens
        assert "75" in tokens

    def test_lowercases(self) -> None:
        assert "revenue" in tokenize_for_bm25("REVENUE")

    def test_empty_string(self) -> None:
        assert tokenize_for_bm25("") == []
