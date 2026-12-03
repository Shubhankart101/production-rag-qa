"""Part A: Document ingestion, structure-aware chunking, access control, and hybrid retrieval."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import chromadb
from rank_bm25 import BM25Okapi

from fs_tools import DocumentBlock, LoadedDocument, load_company_documents

VALID_SENSITIVITIES = ("public", "internal", "confidential", "restricted")
DEFAULT_RESTRICTED_SENSITIVITY = "restricted"
DEFAULT_RESTRICTED_ROLES = ["exec"]
DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*")

_EMBEDDER_CACHE: dict[str, Any] = {}
_RERANKER_CACHE: dict[str, Any] = {}


def tokenize_for_bm25(text: str) -> list[str]:
    """Tokenize text preserving hyphenated IDs, version strings, and numbers."""
    raw_tokens = TOKEN_RE.findall(text.lower())
    expanded: list[str] = []
    for tok in raw_tokens:
        expanded.append(tok)
        if "-" in tok or "/" in tok or "." in tok:
            for part in re.split(r"[\-/.]", tok):
                if part and part != tok:
                    expanded.append(part)
    return expanded


@dataclass
class ChunkRecord:
    """Single indexed chunk with full access-control and citation metadata."""

    chunk_id: str
    doc_id: str
    title: str
    department: str
    sensitivity: str
    allowed_roles: list[str]
    last_updated: str
    heading_path: str
    chunk_index: int
    source_file: str
    doc_format: str
    excerpt: str
    indexed_text: str
    access_defaulted: bool = False


@dataclass
class RetrievedChunk:
    """Chunk returned by retrieval along with semantic, keyword, and fusion scores."""

    chunk_id: str
    doc_id: str
    title: str
    department: str
    sensitivity: str
    allowed_roles: list[str]
    last_updated: str
    heading_path: str
    excerpt: str
    indexed_text: str
    semantic_score: float = 0.0
    keyword_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float | None = None
    rank: int = 0


@dataclass
class RetrievalResult:
    """Full output of a permission-filtered retrieval query including stage latencies."""

    query: str
    user_role: str
    mode: str
    access_filter: dict[str, Any]
    chunks: list[RetrievedChunk] = field(default_factory=list)
    stage_latencies_ms: dict[str, float] = field(default_factory=dict)


class Embedder(Protocol):
    """Protocol for embedding backends."""

    model_name: str

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate normalized dense vectors for a batch of strings."""


class HuggingFaceEmbedder:
    """Local HuggingFace SentenceTransformer embedding backend."""

    def __init__(self, model_name: str = DEFAULT_EMBEDDING_MODEL) -> None:
        self.model_name = model_name
        if model_name not in _EMBEDDER_CACHE:
            from sentence_transformers import SentenceTransformer

            _EMBEDDER_CACHE[model_name] = SentenceTransformer(model_name)
        self._model = _EMBEDDER_CACHE[model_name]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return vectors.tolist()


class OpenAIEmbedder:
    """OpenAI embedding backend (requires OPENAI_API_KEY)."""

    def __init__(self, model_name: str = "text-embedding-3-small") -> None:
        from openai import OpenAI

        self.model_name = model_name
        self._client = OpenAI()

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        resp = self._client.embeddings.create(model=self.model_name, input=texts)
        return [item.embedding for item in resp.data]


def get_embedder(provider: str = "huggingface", model_name: str | None = None) -> Embedder:
    """Instantiate an embedding provider ('huggingface' or 'openai')."""
    normalized = provider.strip().lower()
    if normalized == "huggingface":
        return HuggingFaceEmbedder(model_name or DEFAULT_EMBEDDING_MODEL)
    if normalized == "openai":
        return OpenAIEmbedder(model_name or "text-embedding-3-small")
    raise ValueError(f"Unsupported embedding provider: {provider}")


def _get_reranker(model_name: str = DEFAULT_RERANKER_MODEL) -> Any:
    if model_name not in _RERANKER_CACHE:
        from sentence_transformers import CrossEncoder

        _RERANKER_CACHE[model_name] = CrossEncoder(model_name)
    return _RERANKER_CACHE[model_name]


def resolve_access_metadata(doc: LoadedDocument) -> dict[str, Any]:
    """Normalize required metadata fields and fail closed when access rules are missing."""
    meta = doc.metadata or {}
    raw_sensitivity = str(meta.get("sensitivity") or "").strip().lower()
    raw_roles = meta.get("allowed_roles")

    if isinstance(raw_roles, str):
        roles = [r.strip().lower() for r in raw_roles.split(",") if r.strip()]
    elif isinstance(raw_roles, list):
        roles = [str(r).strip().lower() for r in raw_roles if str(r).strip()]
    else:
        roles = []

    # Security invariant: undeclared or incomplete access rules MUST default to most restrictive.
    access_defaulted = False
    if raw_sensitivity not in VALID_SENSITIVITIES or not roles:
        sensitivity = DEFAULT_RESTRICTED_SENSITIVITY
        roles = list(DEFAULT_RESTRICTED_ROLES)
        access_defaulted = True
    else:
        sensitivity = raw_sensitivity

    return {
        "doc_id": doc.doc_id,
        "title": doc.title,
        "department": str(meta.get("department") or "General"),
        "sensitivity": sensitivity,
        "allowed_roles": sorted(set(roles)),
        "last_updated": str(meta.get("last_updated") or "1970-01-01"),
        "access_defaulted": access_defaulted,
    }


def _heading_path_from_stack(stack: list[tuple[int, str]], doc_title: str) -> str:
    if not stack:
        return doc_title
    # Omit redundant H1 when it merely repeats the document title and deeper headings exist
    if len(stack) > 1 and stack[0][0] == 1 and stack[0][1].strip().lower() == doc_title.strip().lower():
        labels = [text for _, text in stack[1:]]
    else:
        labels = [text for _, text in stack]
    return " > ".join(labels)


def _split_oversized_table(table_text: str, max_chars: int) -> list[str]:
    """Split an unusually large Markdown table on row boundaries while preserving headers."""
    lines = [ln for ln in table_text.splitlines() if ln.strip()]
    if len(lines) <= 3 or len(table_text) <= max_chars:
        return [table_text]

    header_block = lines[:2] if len(lines) >= 2 and set(lines[1].replace("|", "").replace("-", "").strip()) == set() else lines[:1]
    body_rows = lines[len(header_block) :]
    parts: list[str] = []
    current = list(header_block)
    for row in body_rows:
        candidate = "\n".join(current + [row])
        if len(candidate) > max_chars and len(current) > len(header_block):
            parts.append("\n".join(current))
            current = list(header_block) + [row]
        else:
            current.append(row)
    if len(current) > len(header_block):
        parts.append("\n".join(current))
    return parts


def chunk_document_structural(
    doc: LoadedDocument,
    max_chunk_chars: int = 900,
) -> list[ChunkRecord]:
    """Chunk a document by headings, sections, and intact tables with heading paths."""
    access = resolve_access_metadata(doc)
    heading_stack: list[tuple[int, str]] = []
    chunks: list[ChunkRecord] = []
    buf_blocks: list[str] = []
    buf_heading_path = doc.title

    def flush_buffer() -> None:
        if not buf_blocks:
            return
        body = "\n\n".join(buf_blocks).strip()
        buf_blocks.clear()
        if not body:
            return
        idx = len(chunks) + 1
        indexed = f"{doc.title} | {buf_heading_path}\n{body}"
        chunks.append(
            ChunkRecord(
                chunk_id=f"{doc.doc_id}:{idx}",
                doc_id=access["doc_id"],
                title=access["title"],
                department=access["department"],
                sensitivity=access["sensitivity"],
                allowed_roles=list(access["allowed_roles"]),
                last_updated=access["last_updated"],
                heading_path=buf_heading_path,
                chunk_index=idx,
                source_file=doc.file_path.name,
                doc_format=doc.doc_format,
                excerpt=body,
                indexed_text=indexed,
                access_defaulted=access["access_defaulted"],
            )
        )

    blocks = doc.blocks or [DocumentBlock(kind="paragraph", text=doc.raw_text)]
    for block in blocks:
        if block.kind == "heading":
            flush_buffer()
            while heading_stack and heading_stack[-1][0] >= block.level:
                heading_stack.pop()
            heading_stack.append((block.level, block.text))
            buf_heading_path = _heading_path_from_stack(heading_stack, doc.title)
            continue

        pieces = _split_oversized_table(block.text, max_chunk_chars * 2) if block.kind == "table" else [block.text]
        for piece in pieces:
            projected_len = sum(len(b) for b in buf_blocks) + len(piece) + (2 * len(buf_blocks))
            if buf_blocks and projected_len > max_chunk_chars:
                flush_buffer()
            buf_blocks.append(piece)

    flush_buffer()
    return chunks


def chunk_document_fixed(
    doc: LoadedDocument,
    chunk_size: int = 240,
    overlap: int = 40,
) -> list[ChunkRecord]:
    """Fixed-size sliding-window chunker (baseline for notebook comparison)."""
    access = resolve_access_metadata(doc)
    text = re.sub(r"\s+", " ", doc.raw_text).strip()
    if not text:
        return []

    step = max(chunk_size - overlap, 1)
    chunks: list[ChunkRecord] = []
    pos = 0
    while pos < len(text):
        snippet = text[pos : pos + chunk_size].strip()
        if snippet:
            idx = len(chunks) + 1
            chunks.append(
                ChunkRecord(
                    chunk_id=f"{doc.doc_id}:{idx}",
                    doc_id=access["doc_id"],
                    title=access["title"],
                    department=access["department"],
                    sensitivity=access["sensitivity"],
                    allowed_roles=list(access["allowed_roles"]),
                    last_updated=access["last_updated"],
                    heading_path="fixed_window",
                    chunk_index=idx,
                    source_file=doc.file_path.name,
                    doc_format=doc.doc_format,
                    excerpt=snippet,
                    indexed_text=snippet,
                    access_defaulted=access["access_defaulted"],
                )
            )
        if pos + chunk_size >= len(text):
            break
        pos += step
    return chunks


class RAGPipeline:
    """Access-controlled hybrid retrieval pipeline backed by ChromaDB and BM25."""

    def __init__(
        self,
        persist_dir: Path | str | None = None,
        collection_name: str = "company_docs",
        embedding_provider: str = "huggingface",
        embedding_model: str | None = None,
        use_reranker: bool = False,
    ) -> None:
        self.persist_dir = Path(persist_dir).resolve() if persist_dir else None
        self.collection_name = collection_name
        self.embedder = get_embedder(embedding_provider, embedding_model)
        self.use_reranker = use_reranker

        if self.persist_dir:
            self.persist_dir.mkdir(parents=True, exist_ok=True)
            self.client = chromadb.PersistentClient(path=str(self.persist_dir))
        else:
            self.client = chromadb.EphemeralClient()

        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        self.chunks: list[ChunkRecord] = []
        self._chunk_by_id: dict[str, ChunkRecord] = {}
        self._bm25: BM25Okapi | None = None
        self._bm25_tokens: list[list[str]] = []

        if self.persist_dir and self._chunks_store_path().is_file():
            self._load_bm25_store()

    def _chunks_store_path(self) -> Path:
        assert self.persist_dir is not None
        return self.persist_dir / f"{self.collection_name}_chunks.json"

    def _rebuild_bm25(self) -> None:
        self._chunk_by_id = {c.chunk_id: c for c in self.chunks}
        self._bm25_tokens = [tokenize_for_bm25(c.indexed_text) for c in self.chunks]
        self._bm25 = BM25Okapi(self._bm25_tokens) if self._bm25_tokens else None

    def _save_bm25_store(self) -> None:
        if not self.persist_dir:
            return
        payload = [asdict(c) for c in self.chunks]
        self._chunks_store_path().write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def _load_bm25_store(self) -> None:
        raw = json.loads(self._chunks_store_path().read_text(encoding="utf-8"))
        self.chunks = [ChunkRecord(**item) for item in raw]
        self._rebuild_bm25()

    def ingest(
        self,
        docs_dir: Path | str,
        chunking_strategy: str = "structural",
        max_chunk_chars: int = 900,
        fixed_chunk_size: int = 240,
        fixed_overlap: int = 40,
        reset: bool = True,
    ) -> dict[str, Any]:
        """Load, chunk, embed, and index all documents into ChromaDB and BM25."""
        t0 = time.perf_counter()
        docs = load_company_documents(Path(docs_dir))

        all_chunks: list[ChunkRecord] = []
        for doc in docs:
            if chunking_strategy == "structural":
                all_chunks.extend(chunk_document_structural(doc, max_chunk_chars=max_chunk_chars))
            elif chunking_strategy == "fixed":
                all_chunks.extend(
                    chunk_document_fixed(doc, chunk_size=fixed_chunk_size, overlap=fixed_overlap)
                )
            else:
                raise ValueError(f"Unknown chunking_strategy: {chunking_strategy}")

        if reset:
            try:
                self.client.delete_collection(name=self.collection_name)
            except Exception:
                pass
            self.collection = self.client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )

        self.chunks = all_chunks
        self._rebuild_bm25()
        self._save_bm25_store()

        if all_chunks:
            texts = [c.indexed_text for c in all_chunks]
            embeddings = self.embedder.embed_texts(texts)
            metadatas = [
                {
                    "doc_id": c.doc_id,
                    "title": c.title,
                    "department": c.department,
                    "sensitivity": c.sensitivity,
                    "allowed_roles": list(c.allowed_roles),
                    "last_updated": c.last_updated,
                    "chunk_id": c.chunk_id,
                    "heading_path": c.heading_path,
                    "chunk_index": c.chunk_index,
                    "source_file": c.source_file,
                    "doc_format": c.doc_format,
                    "access_defaulted": c.access_defaulted,
                }
                for c in all_chunks
            ]
            self.collection.add(
                ids=[c.chunk_id for c in all_chunks],
                embeddings=embeddings,
                documents=texts,
                metadatas=metadatas,
            )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "documents_loaded": len(docs),
            "chunks_indexed": len(all_chunks),
            "chunking_strategy": chunking_strategy,
            "defaulted_restricted_docs": sum(
                1 for d in docs if resolve_access_metadata(d)["access_defaulted"]
            ),
            "elapsed_ms": round(elapsed_ms, 2),
        }

    def _build_chroma_where(self, role: str, department: str | None = None) -> dict[str, Any]:
        role_filter: dict[str, Any] = {"allowed_roles": {"$contains": role}}
        if department:
            return {"$and": [role_filter, {"department": {"$eq": department}}]}
        return role_filter

    def _semantic_search(
        self,
        query_embedding: list[float],
        where_filter: dict[str, Any],
        n_results: int,
    ) -> list[tuple[str, float]]:
        if not self.chunks or n_results <= 0:
            return []
        res = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=min(n_results, len(self.chunks)),
            where=where_filter,
            include=["distances", "metadatas"],
        )
        ids = (res.get("ids") or [[]])[0]
        distances = (res.get("distances") or [[]])[0]
        return [
            (cid, max(0.0, 1.0 - float(dist)))
            for cid, dist in zip(ids, distances)
        ]

    def _bm25_search(
        self,
        query: str,
        role: str,
        n_results: int,
        department: str | None = None,
    ) -> list[tuple[str, float]]:
        """Run BM25 only across indices authorized for role (filter applied before selection)."""
        if self._bm25 is None or not self.chunks or n_results <= 0:
            return []

        eligible_indices = [
            idx
            for idx, chunk in enumerate(self.chunks)
            if role in chunk.allowed_roles and (not department or chunk.department == department)
        ]
        if not eligible_indices:
            return []

        q_tokens = tokenize_for_bm25(query)
        if not q_tokens:
            return []

        scores = self._bm25.get_scores(q_tokens)
        scored = [
            (self.chunks[idx].chunk_id, float(scores[idx]))
            for idx in eligible_indices
            if scores[idx] > 0.0
        ]
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:n_results]

    def retrieve(
        self,
        query: str,
        user_role: str,
        top_k: int = 5,
        mode: str = "hybrid",
        use_reranker: bool | None = None,
        department: str | None = None,
        rrf_k: int = 60,
    ) -> RetrievalResult:
        """Retrieve top_k chunks strictly filtered to user_role inside DB & BM25 queries."""
        t_start = time.perf_counter()
        role = (user_role or "").strip().lower()
        where_filter = self._build_chroma_where(role or "__unauthorized__", department=department)

        if not role or not self.chunks:
            return RetrievalResult(
                query=query,
                user_role=role,
                mode=mode,
                access_filter=where_filter,
                chunks=[],
                stage_latencies_ms={"total_retrieval_ms": round((time.perf_counter() - t_start) * 1000.0, 2)},
            )

        candidate_pool = max(top_k * 4, 20)
        semantic_hits: list[tuple[str, float]] = []
        keyword_hits: list[tuple[str, float]] = []
        latencies: dict[str, float] = {}

        if mode in {"hybrid", "semantic"}:
            t_emb = time.perf_counter()
            q_emb = self.embedder.embed_texts([query])[0]
            latencies["embed_query_ms"] = round((time.perf_counter() - t_emb) * 1000.0, 2)

            t_sem = time.perf_counter()
            semantic_hits = self._semantic_search(q_emb, where_filter, candidate_pool)
            latencies["semantic_search_ms"] = round((time.perf_counter() - t_sem) * 1000.0, 2)
        else:
            latencies["embed_query_ms"] = 0.0
            latencies["semantic_search_ms"] = 0.0

        if mode in {"hybrid", "keyword", "bm25"}:
            t_bm25 = time.perf_counter()
            keyword_hits = self._bm25_search(query, role, candidate_pool, department=department)
            latencies["bm25_search_ms"] = round((time.perf_counter() - t_bm25) * 1000.0, 2)
        else:
            latencies["bm25_search_ms"] = 0.0

        t_fuse = time.perf_counter()
        semantic_scores = dict(semantic_hits)
        keyword_scores = dict(keyword_hits)
        semantic_ranks = {cid: r for r, (cid, _) in enumerate(semantic_hits, start=1)}
        keyword_ranks = {cid: r for r, (cid, _) in enumerate(keyword_hits, start=1)}

        candidate_ids: list[str] = []
        seen: set[str] = set()
        for cid, _ in semantic_hits + keyword_hits:
            if cid not in seen:
                seen.add(cid)
                candidate_ids.append(cid)

        fused: list[tuple[str, float]] = []
        for cid in candidate_ids:
            if mode == "semantic":
                score = semantic_scores.get(cid, 0.0)
            elif mode in {"keyword", "bm25"}:
                score = keyword_scores.get(cid, 0.0)
            elif mode == "hybrid":
                score = 0.0
                if cid in semantic_ranks:
                    score += 1.0 / (rrf_k + semantic_ranks[cid])
                if cid in keyword_ranks:
                    score += 1.0 / (rrf_k + keyword_ranks[cid])
            else:
                raise ValueError(f"Unsupported retrieval mode: {mode}")
            fused.append((cid, score))

        fused.sort(key=lambda item: item[1], reverse=True)
        latencies["fusion_ms"] = round((time.perf_counter() - t_fuse) * 1000.0, 2)

        rerank_enabled = self.use_reranker if use_reranker is None else use_reranker
        rerank_scores: dict[str, float] = {}
        if rerank_enabled and fused:
            t_rr = time.perf_counter()
            pool = fused[: max(top_k * 3, 12)]
            reranker = _get_reranker()
            pairs = [(query, self._chunk_by_id[cid].indexed_text) for cid, _ in pool]
            preds = reranker.predict(pairs)
            for (cid, _), s in zip(pool, preds):
                rerank_scores[cid] = float(s)
            fused = sorted(pool, key=lambda item: rerank_scores[item[0]], reverse=True)
            latencies["rerank_ms"] = round((time.perf_counter() - t_rr) * 1000.0, 2)
        else:
            latencies["rerank_ms"] = 0.0

        results: list[RetrievedChunk] = []
        for rank_idx, (cid, score) in enumerate(fused[:top_k], start=1):
            rec = self._chunk_by_id[cid]
            if role not in rec.allowed_roles:
                raise RuntimeError(f"Access control invariant violated for chunk {cid} and role {role}")
            results.append(
                RetrievedChunk(
                    chunk_id=rec.chunk_id,
                    doc_id=rec.doc_id,
                    title=rec.title,
                    department=rec.department,
                    sensitivity=rec.sensitivity,
                    allowed_roles=list(rec.allowed_roles),
                    last_updated=rec.last_updated,
                    heading_path=rec.heading_path,
                    excerpt=rec.excerpt,
                    indexed_text=rec.indexed_text,
                    semantic_score=round(semantic_scores.get(cid, 0.0), 4),
                    keyword_score=round(keyword_scores.get(cid, 0.0), 4),
                    rrf_score=round(score, 6),
                    rerank_score=round(rerank_scores[cid], 4) if cid in rerank_scores else None,
                    rank=rank_idx,
                )
            )

        latencies["total_retrieval_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
        return RetrievalResult(
            query=query,
            user_role=role,
            mode=mode,
            access_filter=where_filter,
            chunks=results,
            stage_latencies_ms=latencies,
        )


def _main() -> None:
    parser = argparse.ArgumentParser(description="Ingest documents or run hybrid retrieval.")
    parser.add_argument("--docs", default="data/documents", help="Path to company documents folder.")
    parser.add_argument("--persist", default=".rag_index", help="Path to persist ChromaDB + BM25 index.")
    parser.add_argument("--ingest", action="store_true", help="Ingest documents into the index.")
    parser.add_argument("--strategy", default="structural", choices=["structural", "fixed"])
    parser.add_argument("--query", default=None, help="Optional query to run after loading/ingesting.")
    parser.add_argument("--role", default="employee", help="User role for access-controlled search.")
    parser.add_argument("--mode", default="hybrid", choices=["hybrid", "semantic", "keyword"])
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--rerank", action="store_true", help="Enable CrossEncoder reranking.")
    args = parser.parse_args()

    pipeline = RAGPipeline(persist_dir=args.persist, use_reranker=args.rerank)
    if args.ingest or not pipeline.chunks:
        stats = pipeline.ingest(args.docs, chunking_strategy=args.strategy)
        print(json.dumps({"ingest": stats}, indent=2))

    if args.query:
        res = pipeline.retrieve(args.query, user_role=args.role, top_k=args.top_k, mode=args.mode)
        print(
            json.dumps(
                {
                    "query": res.query,
                    "user_role": res.user_role,
                    "access_filter": res.access_filter,
                    "stage_latencies_ms": res.stage_latencies_ms,
                    "chunks": [
                        {
                            "rank": c.rank,
                            "chunk_id": c.chunk_id,
                            "doc_id": c.doc_id,
                            "sensitivity": c.sensitivity,
                            "heading_path": c.heading_path,
                            "semantic_score": c.semantic_score,
                            "keyword_score": c.keyword_score,
                            "rrf_score": c.rrf_score,
                            "rerank_score": c.rerank_score,
                        }
                        for c in res.chunks
                    ],
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    _main()
