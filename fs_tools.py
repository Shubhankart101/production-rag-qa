"""Safe filesystem tools for discovering and loading company documents (PDF, DOCX, MD, TXT)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from docx import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {".md", ".txt", ".docx", ".pdf"}
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
NUMBERED_HEADING_RE = re.compile(r"^(?:\d+(?:\.\d+)*|[A-Z])\.\s+[A-Z][A-Za-z0-9 &/,\-()]{2,80}$")


@dataclass
class DocumentBlock:
    """A single structural element extracted from a source document."""

    kind: str  # "heading" | "paragraph" | "table"
    text: str
    level: int = 0


@dataclass
class LoadedDocument:
    """Raw loaded document alongside declared metadata from manifest or frontmatter."""

    doc_id: str
    title: str
    file_path: Path
    doc_format: str
    raw_text: str
    blocks: list[DocumentBlock]
    metadata: dict[str, Any] = field(default_factory=dict)


def resolve_safe_path(root: Path, target: Path | str) -> Path:
    """Resolve target path and verify it stays strictly within root."""
    root_resolved = root.resolve()
    target_path = Path(target)
    candidate = target_path.resolve() if target_path.is_absolute() else (root_resolved / target_path).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise PermissionError(f"Path traversal blocked outside {root_resolved}: {candidate}") from exc
    return candidate


def list_document_files(docs_dir: Path) -> list[Path]:
    """List supported document files inside docs_dir in deterministic sorted order."""
    root_resolved = docs_dir.resolve()
    if not root_resolved.is_dir():
        raise FileNotFoundError(f"Documents directory not found: {root_resolved}")

    files: list[Path] = []
    for item in sorted(root_resolved.rglob("*")):
        if not item.is_file():
            continue
        if item.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        resolve_safe_path(root_resolved, item)
        files.append(item)
    return files


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Extract optional YAML frontmatter from Markdown or TXT text."""
    lines = text.splitlines()
    if len(lines) >= 3 and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                fm_raw = "\n".join(lines[1:idx])
                parsed = yaml.safe_load(fm_raw) or {}
                if not isinstance(parsed, dict):
                    parsed = {}
                body = "\n".join(lines[idx + 1 :]).lstrip("\n")
                return parsed, body
    return {}, text


def _flush_paragraph(buf: list[str], blocks: list[DocumentBlock]) -> None:
    if not buf:
        return
    joined = "\n".join(buf).strip()
    if joined:
        blocks.append(DocumentBlock(kind="paragraph", text=joined))
    buf.clear()


def parse_markdown_blocks(text: str) -> list[DocumentBlock]:
    """Parse Markdown text into ordered heading, paragraph, and intact table blocks."""
    blocks: list[DocumentBlock] = []
    para_buf: list[str] = []
    lines = text.splitlines()
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        heading_match = HEADING_RE.match(stripped)
        if heading_match:
            _flush_paragraph(para_buf, blocks)
            level = len(heading_match.group(1))
            blocks.append(DocumentBlock(kind="heading", text=heading_match.group(2).strip(), level=level))
            i += 1
            continue

        # Keep Markdown pipe tables completely intact as a single block
        if stripped.startswith("|") and "|" in stripped[1:]:
            _flush_paragraph(para_buf, blocks)
            table_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i].rstrip())
                i += 1
            blocks.append(DocumentBlock(kind="table", text="\n".join(table_lines)))
            continue

        if not stripped:
            _flush_paragraph(para_buf, blocks)
        else:
            para_buf.append(line.rstrip())
        i += 1

    _flush_paragraph(para_buf, blocks)
    return blocks


def parse_txt_blocks(text: str) -> list[DocumentBlock]:
    """Parse plain text with Setext/hash headings and TSV tables into structural blocks."""
    blocks: list[DocumentBlock] = []
    para_buf: list[str] = []
    lines = text.splitlines()
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Setext underline headings (=== for H1, --- for H2)
        if i + 1 < len(lines) and stripped:
            next_stripped = lines[i + 1].strip()
            if len(next_stripped) >= 3 and set(next_stripped) == {"="}:
                _flush_paragraph(para_buf, blocks)
                blocks.append(DocumentBlock(kind="heading", text=stripped, level=1))
                i += 2
                continue
            if len(next_stripped) >= 3 and set(next_stripped) == {"-"}:
                _flush_paragraph(para_buf, blocks)
                blocks.append(DocumentBlock(kind="heading", text=stripped, level=2))
                i += 2
                continue

        heading_match = HEADING_RE.match(stripped)
        if heading_match:
            _flush_paragraph(para_buf, blocks)
            blocks.append(
                DocumentBlock(kind="heading", text=heading_match.group(2).strip(), level=len(heading_match.group(1)))
            )
            i += 1
            continue

        # Tab-delimited tables kept intact
        if "\t" in line:
            _flush_paragraph(para_buf, blocks)
            table_lines: list[str] = []
            while i < len(lines) and "\t" in lines[i]:
                cols = [c.strip() for c in lines[i].split("\t")]
                table_lines.append("| " + " | ".join(cols) + " |")
                if len(table_lines) == 1:
                    table_lines.append("| " + " | ".join(["---"] * len(cols)) + " |")
                i += 1
            blocks.append(DocumentBlock(kind="table", text="\n".join(table_lines)))
            continue

        if not stripped:
            _flush_paragraph(para_buf, blocks)
        else:
            para_buf.append(line.rstrip())
        i += 1

    _flush_paragraph(para_buf, blocks)
    return blocks


def _docx_table_to_markdown(table: Table) -> str:
    rows_text: list[list[str]] = []
    for row in table.rows:
        rows_text.append([cell.text.strip().replace("\n", " ") for cell in row.cells])
    if not rows_text:
        return ""
    lines = ["| " + " | ".join(rows_text[0]) + " |"]
    lines.append("| " + " | ".join(["---"] * len(rows_text[0])) + " |")
    for r in rows_text[1:]:
        lines.append("| " + " | ".join(r) + " |")
    return "\n".join(lines)


def read_docx_blocks(path: Path) -> tuple[list[DocumentBlock], str]:
    """Load a DOCX file preserving exact interleaving of headings, paragraphs, and tables."""
    doc = DocxDocument(str(path))
    blocks: list[DocumentBlock] = []
    raw_parts: list[str] = []

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style_name = (para.style.name if para.style else "") or ""
            if style_name.startswith("Heading"):
                parts = style_name.split()
                level = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 2
                blocks.append(DocumentBlock(kind="heading", text=text, level=level))
                raw_parts.append(f"{'#' * level} {text}")
            elif "Bullet" in style_name:
                blocks.append(DocumentBlock(kind="paragraph", text=f"- {text}"))
                raw_parts.append(f"- {text}")
            else:
                blocks.append(DocumentBlock(kind="paragraph", text=text))
                raw_parts.append(text)
        elif isinstance(child, CT_Tbl):
            table = Table(child, doc)
            md_table = _docx_table_to_markdown(table)
            if md_table:
                blocks.append(DocumentBlock(kind="table", text=md_table))
                raw_parts.append(md_table)

    return blocks, "\n\n".join(raw_parts)


def read_pdf_blocks(path: Path) -> tuple[list[DocumentBlock], str]:
    """Load a PDF file via pypdf and reconstruct heading and paragraph/table blocks."""
    reader = PdfReader(str(path))
    pages_text = [page.extract_text() or "" for page in reader.pages]
    raw_text = "\n".join(pages_text).strip()

    blocks: list[DocumentBlock] = []
    para_buf: list[str] = []

    for raw_line in raw_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            _flush_paragraph(para_buf, blocks)
            continue

        heading_match = HEADING_RE.match(stripped)
        if heading_match:
            _flush_paragraph(para_buf, blocks)
            blocks.append(
                DocumentBlock(kind="heading", text=heading_match.group(2).strip(), level=len(heading_match.group(1)))
            )
            continue

        if NUMBERED_HEADING_RE.match(stripped):
            _flush_paragraph(para_buf, blocks)
            blocks.append(DocumentBlock(kind="heading", text=stripped, level=2))
            continue

        para_buf.append(stripped)

    _flush_paragraph(para_buf, blocks)
    return blocks, raw_text


def load_manifest(docs_dir: Path) -> dict[str, dict[str, Any]]:
    """Load optional manifest.json or manifest.yaml indexed by filename."""
    for candidate in ("manifest.json", "manifest.yaml", "manifest.yml"):
        manifest_path = docs_dir / candidate
        if manifest_path.is_file():
            content = manifest_path.read_text(encoding="utf-8")
            items = json.loads(content) if candidate.endswith(".json") else (yaml.safe_load(content) or [])
            by_file: dict[str, dict[str, Any]] = {}
            for entry in items:
                if isinstance(entry, dict) and entry.get("filename"):
                    by_file[str(entry["filename"])] = entry
            return by_file
    return {}


def load_company_documents(docs_dir: Path | str) -> list[LoadedDocument]:
    """Discover and parse all supported documents under docs_dir using safe FS tools."""
    docs_root = Path(docs_dir).resolve()
    manifest_map = load_manifest(docs_root)
    files = list_document_files(docs_root)
    loaded: list[LoadedDocument] = []

    for file_path in files:
        rel_name = file_path.relative_to(docs_root).as_posix()
        meta = dict(manifest_map.get(rel_name) or manifest_map.get(file_path.name) or {})
        ext = file_path.suffix.lower()

        if ext in {".md", ".txt"}:
            text = file_path.read_text(encoding="utf-8")
            fm_meta, body = parse_frontmatter(text)
            merged_meta = {**fm_meta, **meta}
            blocks = parse_markdown_blocks(body) if ext == ".md" else parse_txt_blocks(body)
            raw_text = body
        elif ext == ".docx":
            merged_meta = meta
            blocks, raw_text = read_docx_blocks(file_path)
        elif ext == ".pdf":
            merged_meta = meta
            blocks, raw_text = read_pdf_blocks(file_path)
        else:
            continue

        doc_id = str(merged_meta.get("doc_id") or file_path.stem)
        inferred_title = next((b.text for b in blocks if b.kind == "heading"), file_path.stem.replace("_", " ").title())
        title = str(merged_meta.get("title") or inferred_title)

        loaded.append(
            LoadedDocument(
                doc_id=doc_id,
                title=title,
                file_path=file_path,
                doc_format=ext.lstrip("."),
                raw_text=raw_text,
                blocks=blocks,
                metadata=merged_meta,
            )
        )

    return loaded
