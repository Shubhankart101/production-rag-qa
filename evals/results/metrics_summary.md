### Evaluation Metrics Summary

- **Configuration**: strategy=`structural`, mode=`hybrid`, reranker=`False`, K=`5`, questions=`55`

| Metric | Value | Threshold | Status |
| --- | --- | --- | --- |
| Recall@5 | 1.0000 | >= 0.90 | PASS |
| MRR | 1.0000 | >= 0.85 | PASS |
| Answer Correctness | 1.0000 | >= 0.95 | PASS |
| Citation Accuracy | 1.0000 | >= 0.98 | PASS |
| Faithfulness | 1.0000 | >= 0.95 | PASS |
| Permission Leak Rate | 0.0000 | == 0.00 | PASS |
| End-to-End Latency (p50 / p95) | 135.1ms / 277.0ms | p95 <= 2000ms | PASS |

### Per-Stage Latency Breakdown (ms)

| Stage | p50 (ms) | p95 (ms) |
| --- | --- | --- |
| `embed_query_ms` | 8.95 | 11.56 |
| `semantic_search_ms` | 2.77 | 3.56 |
| `bm25_search_ms` | 0.30 | 0.50 |
| `fusion_ms` | 0.03 | 0.05 |
| `rerank_ms` | 0.00 | 0.00 |
| `total_retrieval_ms` | 12.21 | 15.20 |
| `prompt_build_ms` | 0.01 | 0.01 |
| `generation_ms` | 123.02 | 264.78 |
| `total_ms` | 135.07 | 277.03 |

**CI GATE PASSED: All metrics meet or exceed thresholds with 0 permission leaks.**
