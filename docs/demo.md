# Demo Scripts

Two scripts cover the same four use cases (RBAC, cited answers with traces, retrieval quality, CI gate). Both use the real engine, index and eval runner, so everything on screen is genuine output.

| Script | Story |
| --- | --- |
| [`demo1.py`](../demo1.py) | Happy path: every use case works |
| [`demo2.py`](../demo2.py) | Failure path: every use case is attacked or broken, and the system fails safe |

## Running them

```bash
python demo1.py              # interactive: press Enter between scenes
python demo1.py --auto       # no pauses
python demo1.py --skip-eval  # skip scene 4 (the slowest)

python demo2.py              # same flags
```

If `.rag_index/` is missing or does not match `data/documents/manifest.json`, the scripts rebuild it (and generate the dataset if the folder is missing). Set `TQDM_DISABLE=1` for a cleaner recording.

## Demo 1 - happy path

| # | Scene | What it shows | Talking point |
| --- | --- | --- | --- |
| 1 | RBAC contrast | "What was Q3 revenue?" as `intern` (refusal, no citations) then `finance_manager` ($48.6 million, cited) | The restricted document is filtered before the prompt is built |
| 2 | Cited answer and trace | A cited `employee` answer, access filters, per-chunk scores, stage latencies | Every answer is reproducible from `traces/<trace_id>.json` |
| 3 | Retrieval modes | One question in `keyword`, `semantic` and `hybrid` mode | RRF combines the two rankings |
| 4 | CI gate | `run_evals.py --strict` with `structural` chunking (passes) and `fixed` chunking (fails, exit 1) | A chunking regression is caught before merge |

## Demo 2 - failure cases

| # | Use case | What goes wrong | Expected outcome |
| --- | --- | --- | --- |
| 1 | RBAC | A buggy pipeline searches as `exec` for an intern; a forged intern answer quotes restricted text; unknown or empty roles | Engine raises `PermissionError` (BLOCKED by the engine); the leak auditor reports detected leaks; unknown roles get nothing |
| 2 | Cited answers | The model returns no `[n]` markers, an out-of-range `[9]`, or empty text | All refused with `grounded=False`; nothing uncited is shown |
| 3 | Retrieval limits | Paraphrased questions, out-of-corpus questions (pet insurance, parking), a near-miss identifier (`L9`) | Refused instead of guessing. The extractive answerer fails closed; an LLM via `OPENAI_API_KEY` is the remedy for paraphrases |
| 4 | CI gate | (a) `fixed` chunking, `keyword` mode, `top-k 1` with `--strict`; (b) a canary dataset whose forbidden term appears in a legitimate answer | Both exit 1; (b) shows Permission Leak Rate 1.0 |

The closing line, "every failure was contained", confirms none of the failures produced a leak or an ungrounded answer.

## Notes

- Eval scenes write to temporary directories, so `evals/results/` is not overwritten.
- Traces are written to `traces/` (git-ignored).
- Expected gate results on the 55-question set: `structural` passes with all metrics 1.0000 and 0 leaks; `fixed` fails the correctness and citation gates.
- No OpenAI key is needed. The data scenes in both demos draw on all 34 documents in `data/documents/`.
- Both scripts are exercised by `tests/test_extra_data.py` (`--auto --skip-eval`).
- To demo the HTTP service instead, see [api.md](api.md).
