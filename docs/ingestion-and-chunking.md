# Ingestion and Chunking

## Supported formats

| Format | Parser | Notes |
| --- | --- | --- |
| `.md` | `parse_markdown_blocks` | Headings, paragraphs, pipe tables kept as one block; YAML frontmatter supported |
| `.txt` | `parse_txt_blocks` | Setext and hash headings, TSV tables |
| `.docx` | `read_docx_blocks` | Tables converted to Markdown |
| `.pdf` | `read_pdf_blocks` | Text extracted per page; tables arrive flattened one cell per line |

All paths go through `resolve_safe_path`, which rejects traversal outside the document root. Unsupported extensions are ignored.

## Metadata

Metadata comes from `manifest.json` (or `.yaml`) keyed by filename and from YAML frontmatter. **The manifest wins** on conflict.

| Field | Source | Default |
| --- | --- | --- |
| `doc_id` | manifest/frontmatter | file stem |
| `title` | manifest/frontmatter | first heading |
| `department` | manifest | `General` |
| `sensitivity` | manifest | `restricted` (see below) |
| `allowed_roles` | manifest | `["exec"]` (see below) |
| `last_updated` | manifest | `1970-01-01` |

### Fail-closed rule

If `sensitivity` is missing or not one of `public, internal, confidential, restricted`, **or** `allowed_roles` is empty, both are replaced by `restricted` / `["exec"]` and the chunk is flagged `access_defaulted=true`. Partial metadata is not trusted.

Roles are lower-cased, trimmed, de-duplicated and sorted. A comma-separated string is accepted.

## Structural chunking

`chunk_document_structural(doc, max_chunk_chars=900)`:

- Keeps a heading stack, so each chunk gets a `heading_path` such as `Travel Policy > Meals`.
- Starts a new chunk at every heading change.
- Never splits a table. If a table exceeds `max_chunk_chars`, `_split_oversized_table` splits it on row boundaries and **repeats the header** in every part.
- Splits long prose on paragraph boundaries.
- Gives each chunk `chunk_id = <doc_id>:<index>` and copies the document's access metadata onto it.

`chunk_document_fixed` (sliding window, `240` chars / `40` overlap) exists only as an evaluation baseline. Running the eval with `--strategy fixed` is expected to fail the gate.

## PDF table reconstruction

PDF extractors emit a table such as:

```text
Level
Role Title
Midpoint
L4
Senior Engineer
$165,000
```

Answering "midpoint for L4" needs `L4` and `$165,000` in the same unit. `_extract_candidate_units` in [qa_engine.py](../qa_engine.py) rebuilds rows when the first cell matches an identifier (`L1-L9`, `CC#.#`, `SEV-1..4`), using the header lines before the first row, producing `Level: L4; Role Title: Senior Engineer; Midpoint: $165,000`.

This fixed a real regression where `ans_07` was refused because the identifier and value sat on different lines. It is covered by `test_pdf_table_rows_keep_identifier_and_values_together`.

## Indexing

`RAGPipeline.ingest(docs_dir)`:

1. Loads and parses documents.
2. Chunks them.
3. Embeds `indexed_text` with `all-MiniLM-L6-v2` (override via `embedding_model`).
4. Writes vectors and metadata to ChromaDB and rebuilds BM25.
5. With `persist_dir`, saves chunks to `<collection>_chunks.json` so BM25 reloads without re-embedding.

`reset=True` (default) clears the collection first, making ingestion idempotent.

> `chromadb.EphemeralClient()` state is shared across the whole Python process. Two pipelines with the same `collection_name` and `persist_dir=None` will overwrite each other. Use distinct collection names (the test fixtures do) or a `persist_dir`.
