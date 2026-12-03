# Retrieval

`RAGPipeline.retrieve(query, user_role, top_k=5, mode="hybrid", use_reranker=None, department=None, rrf_k=60)`

## Modes

| Mode | Behaviour | Best for |
| --- | --- | --- |
| `semantic` | ChromaDB cosine similarity | Paraphrases ("food each day on a trip") |
| `keyword` | BM25 | Exact identifiers (`SEV-1`, `L4`, `CC4.1`) |
| `hybrid` (default) | Both, fused with RRF | Everything |

## Pipeline

1. **Normalise role** (`strip().lower()`). Empty role returns no chunks.
2. **Build access filter**, for example `{"allowed_roles": {"$contains": "employee"}}`, plus optional department.
3. **Semantic search** over `max(top_k*4, 20)` candidates, filtered by the database.
4. **BM25 search**, pre-filtered to chunks whose `allowed_roles` contains the role.
5. **Reciprocal Rank Fusion**: `score = sum(1 / (rrf_k + rank))` over both lists, `rrf_k = 60`.
6. **Optional rerank** with `cross-encoder/ms-marco-MiniLM-L-6-v2`.
7. **Return top_k** with `rank`, `semantic_score`, `keyword_score`, `rrf_score`, `rerank_score` and stage latencies.

## BM25 tokenizer

`tokenize_for_bm25` keeps hyphenated and dotted tokens whole **and** adds their parts, so `SEV-1` matches both `sev-1` and `sev`/`1`, and `v2.3` is preserved.

## Why hybrid

Pure vector search ranks "SEV-2" and "SEV-1" almost identically; BM25 separates them. Pure BM25 misses paraphrases. RRF needs no score calibration between the two.

## Reranking

Off by default because it adds latency and the eval is already at ceiling. Enable with `--rerank` in evals or `use_reranker=True`. The notebook compares accuracy and latency.

## Tuning checklist

| Symptom | Try |
| --- | --- |
| Right document, wrong chunk | Smaller `max_chunk_chars`, check heading paths |
| Identifier queries miss | Check tokenizer output for the identifier |
| Paraphrase queries miss | Swap the embedding model, enable rerank |
| Latency too high | Disable rerank, reduce `top_k`, keep the index warm |

Every change should be checked with `python evals/run_evals.py --strict`; see [evaluation.md](evaluation.md).
