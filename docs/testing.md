# Testing

**279 tests** across 9 files. All run offline: the embedding model is cached locally and no Azure access or API keys are needed.

```powershell
python -m pytest                            # everything
python -m pytest tests/test_infra_static.py # infra only (needs just pytest and pyyaml)
python -m pytest -k rbac -v                 # by keyword
python evals/run_evals.py --strict          # quality + zero-leak gate (separate from pytest)
```

## Suites

| File | Scope | Highlights |
| --- | --- | --- |
| [test_fs_tools.py](../tests/test_fs_tools.py) | Parsing and path safety | traversal blocked (relative, nested, absolute); frontmatter edge cases; manifest overrides frontmatter; real corpus loads all formats with unique IDs |
| [test_chunking_and_access.py](../tests/test_chunking_and_access.py) | Chunking, access metadata, tokenizer | six fail-closed metadata cases; heading paths; tables never split; oversized tables keep headers and lose no rows; BM25 keeps `SEV-1` |
| [test_retrieval.py](../tests/test_retrieval.py) | Retrieval and RBAC on the real corpus | every role x query x mode returns only allowed chunks; malformed roles get nothing; restricted docs invisible; semantic vs keyword strengths; idempotent re-ingest |
| [test_qa_engine.py](../tests/test_qa_engine.py) | Answers, refusal, traces, LLM injection | citation markers match citations; table lookup from PDF; single-line PDF rows keep their column header (pypdf 7 style); unanswerable refused; deterministic output; traces on disk and reloadable; LLM output without valid markers refused; LLM never called when nothing is authorised |
| [test_evals_metrics.py](../tests/test_evals_metrics.py) | Eval harness | percentile maths; each metric gates; any leak fails; each leak channel detected; dataset and thresholds integrity |
| [test_api.py](../tests/test_api.py) | HTTP contract | lazy single engine build; payload validation (7 invalid cases); API key; trace endpoint off by default; malformed trace IDs never reach the filesystem |
| [test_infra_static.py](../tests/test_infra_static.py) | Terraform, workflows, Dockerfile | see below |
| [test_rag_system.py](../tests/test_rag_system.py) | Original end-to-end tests | including the PDF table regression test |
| [test_extra_data.py](../tests/test_extra_data.py) | Extra corpus, merged eval set, demos | 34 documents in one folder; manifest reproducible; all four formats; missing rules default to restricted/exec; 55 unique eval cases (33/14/8); full suite passes the gate with 0 leaks; `demo1.py` and `demo2.py` run end to end |

## Infrastructure static tests

These parse the `.tf`, `.tfvars`, workflow YAML and Dockerfile as text, so they run on any CI runner.

- **Layout:** every module has `main/variables/outputs/versions`, pins provider versions, configures no provider, and types every variable.
- **Wiring:** every module is instantiated by the root; every required module input is passed; no unknown arguments are passed.
- **Security posture:** no hardcoded secrets, sensitive variables and outputs, ACR admin off, TLS 1.2, Key Vault RBAC, HTTP rejected, only `AcrPull` and `Key Vault Secrets User` roles, trace endpoint disabled, documents share read-only.
- **Environments:** names match files, state keys differ, prod is Deny/purge-protected/multi-replica.
- **Workflows:** valid YAML, OIDC with no stored credentials, actions pinned, apply needs plan and an environment, saved plan is applied, SHA image tags, least-privilege permissions, eval gate precedes deploy.
- **Dockerfile:** non-root, healthcheck, port consistent with Terraform, `.dockerignore` excludes secrets.

Also run `terraform validate` (see [infrastructure.md](infrastructure.md)); the static tests do not replace it.

## Test isolation notes

- A session-scoped fixture in [conftest.py](../tests/conftest.py) builds the corpus index once (it is the slow part) in its own Chroma collection, `corpus_session`.
- `chromadb.EphemeralClient` is process-wide. Any test that builds another in-memory pipeline must use a unique `collection_name`, otherwise it will reset someone else's collection and cause confusing failures.
- API tests inject an engine with `create_app(engine)`; they never read the real `RAG_DOCS_DIR`.
- Environment variables are changed only through `monkeypatch`.

## Adding tests

1. Prefer the real corpus for behaviour that depends on documents; use small synthetic `LoadedDocument`s for chunking rules.
2. For a bug fix, add the failing case first (see `test_pdf_table_rows_keep_identifier_and_values_together`).
3. For a new Terraform module, the layout and wiring tests pick it up automatically; add a security assertion if it handles secrets or network access.
