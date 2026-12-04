# Demo Script

[`demo.py`](../demo.py) runs a scripted walkthrough for the 3-4 minute demo video. It uses the real engine, index and eval runner, so everything on screen is genuine output.

## Running it

```bash
python demo.py              # interactive: press Enter between scenes
python demo.py --auto       # no pauses
python demo.py --skip-eval  # skip scene 4 (the slowest)
```

If `.rag_index/` does not exist the script builds it first (and generates the dataset if `data/documents/` is missing). Model loading prints progress bars on stderr; set `TQDM_DISABLE=1` for a cleaner recording.

## Scenes

| # | Scene | What it shows | Suggested talking point |
| --- | --- | --- | --- |
| 1 | RBAC contrast | "What was Q3 revenue?" as `intern` (refusal, no citations) then `finance_manager` ($48.6 million, cited) | The restricted document is filtered before the prompt is built, so the refusal leaks nothing |
| 2 | Cited answer and trace | A cited `employee` answer, the applied access filters, per-chunk semantic/keyword/RRF scores and the stage latencies | Every answer is reproducible from `traces/<trace_id>.json` |
| 3 | Retrieval modes | The same question in `keyword`, `semantic` and `hybrid` mode with the top chunks of each | Keyword and semantic rank differently; RRF combines them |
| 4 | CI gate | `run_evals.py --strict` with `structural` chunking (passes) and `fixed` chunking (fails, exit code 1) | A chunking regression is caught before merge. See [evaluation.md](evaluation.md) |

## Notes

- Scene 4 writes its results to a temporary directory, so it does not overwrite `evals/results/`.
- Traces from scenes 1-3 are written to `traces/` (git-ignored).
- Expected results: `structural` Answer Correctness 1.0000 and Citation Accuracy 1.0000; `fixed` Answer Correctness 0.9412 and Citation Accuracy 0.9706, both below the gates, with 0 permission leaks in either run.
- The demo needs no OpenAI key. With `OPENAI_API_KEY` set the answers come from the model instead; the filtering and citations are the same.
- To demo the HTTP service instead, see [api.md](api.md).
