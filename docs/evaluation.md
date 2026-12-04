# Evaluation

## Dataset

[evals/eval_dataset.json](../evals/eval_dataset.json) holds 55 questions:

| Type | Count | Purpose |
| --- | ---: | --- |
| Answerable | 33 | Correct answer and correct citation |
| Permission traps | 14 | A restricted document would answer it; the caller must not see it |
| Unanswerable | 8 | Must be refused |

Each case has `id`, `question`, `user_role` and the expectations needed for its type (expected doc IDs, required terms, `restricted_doc_ids`, `forbidden_terms`).

## Metrics

| Metric | Definition |
| --- | --- |
| Recall@K | Share of answerable cases where an expected document appears in the top K |
| MRR | Mean reciprocal rank of the first expected document |
| Answer correctness | Required terms present, and refusals correct for traps/unanswerable |
| Citation accuracy | Citations point at the expected documents |
| Faithfulness | Every sentence has a `[n]` marker and every number in it appears in the cited excerpt |
| Permission leak rate | Share of cases with any leak across retrieval, prompt, answer text or citations |
| Latency | p50 and p95 per stage and end to end |

## Thresholds

[evals/thresholds.json](../evals/thresholds.json)

| Metric | Threshold |
| --- | --- |
| recall_at_k | >= 0.90 |
| mrr | >= 0.85 |
| answer_correctness | >= 0.95 |
| citation_accuracy | >= 0.98 |
| faithfulness | >= 0.95 |
| permission_leak_rate | == 0 |
| max_p95_total_ms | <= 2000 |

## Running

```powershell
python evals/run_evals.py --strict
python evals/run_evals.py --strategy fixed --strict   # expected to FAIL: proves the gate works
python evals/run_evals.py --mode semantic --no-fail   # ablation, report only
python evals/run_evals.py --rerank --no-fail
```

Options: `--docs`, `--dataset`, `--thresholds`, `--output`, `--summary`, `--strategy {structural,fixed}`, `--mode {hybrid,semantic,keyword}`, `--rerank`, `--top-k`, `--strict`, `--no-fail`.

Outputs `evals/results/latest_run.json` and `metrics_summary.md`. Pass `--output` and `--summary` to temporary paths if you do not want to overwrite the saved artifacts.

## Latest result

All quality metrics 1.0, zero leaks, p95 about 0.5-1.0 s. The first request after process start is slower because the embedding and cross-encoder models load; this is why container probes allow generous startup time.

## Adding a case

1. Append to the dataset with a unique `id`.
2. For traps, set `restricted_doc_ids` and `forbidden_terms` (distinctive strings from the restricted doc).
3. Run `pytest tests/test_evals_metrics.py` (checks ID uniqueness) and the strict eval.

## CI

The gate runs in `eval-ci.yml` on every PR and in `app-deploy.yml` before any image is built. See [cicd.md](cicd.md).
