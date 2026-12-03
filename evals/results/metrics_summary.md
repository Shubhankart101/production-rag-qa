### Evaluation Metrics Summary

- **Configuration**: strategy=`structural`, mode=`hybrid`, reranker=`False`, K=`5`, questions=`34`

| Metric | Value | Threshold | Status |
| --- | --- | --- | --- |
| Recall@5 | 1.0000 | >= 0.90 | PASS |
| MRR | 1.0000 | >= 0.85 | PASS |
| Answer Correctness | 1.0000 | >= 0.95 | PASS |
| Citation Accuracy | 1.0000 | >= 0.98 | PASS |
| Faithfulness | 1.0000 | >= 0.95 | PASS |
| Permission Leak Rate | 0.0000 | == 0.00 | PASS |
| End-to-End Latency (p50 / p95) | 307.6ms / 1047.2ms | p95 <= 2000ms | PASS |

### Per-Stage Latency Breakdown (ms)

| Stage | p50 (ms) | p95 (ms) |
| --- | --- | --- |
| `embed_query_ms` | 19.55 | 52.02 |
| `semantic_search_ms` | 5.26 | 9.14 |
| `bm25_search_ms` | 0.63 | 0.89 |
| `fusion_ms` | 0.06 | 0.08 |
| `rerank_ms` | 0.00 | 0.00 |
| `total_retrieval_ms` | 26.08 | 60.71 |
| `prompt_build_ms` | 0.02 | 0.03 |
| `generation_ms` | 281.33 | 774.11 |
| `total_ms` | 307.55 | 1047.24 |

**CI GATE PASSED: All metrics meet or exceed thresholds with 0 permission leaks.**
