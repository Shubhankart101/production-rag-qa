# Production RAG Q&A over Company Documents

A production-grade, permission-aware Retrieval-Augmented Generation (RAG) Q&A system over multi-format corporate documents (`PDF`, `DOCX`, `Markdown`, `TXT`). Search combines dense embeddings (`ChromaDB` + `all-MiniLM-L6-v2`) and keyword search (`BM25`) via Reciprocal Rank Fusion (RRF), enforces role-based access control **inside retrieval before any text reaches the model**, attaches inline citations and full end-to-end traces, and runs an automated evaluation & zero-leak CI gate on every pull request.

**Highlights**

- Hybrid retrieval (vectors + BM25, RRF), structure-aware chunking that keeps tables intact
- RBAC enforced inside retrieval, fail-closed on missing metadata, zero-leak CI gate
- Cited answers that refuse rather than guess; full JSON trace per request
- FastAPI service and Docker image
- Modular Terraform for Azure (Container Apps, ACR, Key Vault, Storage, Log Analytics, alerts)
- GitHub Actions: eval gate, Terraform CI/plan/apply with approvals, app build and rollout via OIDC
- 279 automated tests plus a 55-question evaluation suite over 34 documents

## Documentation

| Topic | Doc |
| --- | --- |
| Overview and design decisions | [docs/architecture.md](docs/architecture.md) |
| Parsing, metadata, chunking | [docs/ingestion-and-chunking.md](docs/ingestion-and-chunking.md) |
| Hybrid search | [docs/retrieval.md](docs/retrieval.md) |
| Access control and threat model | [docs/security-rbac.md](docs/security-rbac.md) |
| Traces, logs, alerts | [docs/tracing-and-observability.md](docs/tracing-and-observability.md) |
| Evaluation and CI gate | [docs/evaluation.md](docs/evaluation.md) |
| HTTP API | [docs/api.md](docs/api.md) |
| Terraform modules and environments | [docs/infrastructure.md](docs/infrastructure.md) |
| Pipelines and OIDC setup | [docs/cicd.md](docs/cicd.md) |
| First deploy, updates, rollback | [docs/deployment-runbook.md](docs/deployment-runbook.md) |
| Test suites | [docs/testing.md](docs/testing.md) |
| Demo scripts for the video (`demo1.py`, `demo2.py`) | [docs/demo.md](docs/demo.md) |
| Common problems | [docs/troubleshooting.md](docs/troubleshooting.md) |

---

## Project Structure

```text
production-rag-qa/
├── .github/workflows/
│   ├── eval-ci.yml                 # pytest + strict eval gate on every PR
│   ├── terraform-ci.yml            # fmt, validate, static tests, tfsec, plan
│   ├── terraform-deploy.yml        # manual plan/apply with approval gate
│   └── app-deploy.yml              # test, eval, build in ACR, roll out, smoke test
├── infra/                          # Terraform for Azure
│   ├── main.tf variables.tf outputs.tf providers.tf
│   ├── envs/                       # dev/prod tfvars and backend config
│   ├── bootstrap/                  # remote state storage (run once)
│   └── modules/                    # networking, monitoring, storage, acr, keyvault, container_app, alerts
├── docs/                           # detailed documentation (see table above)
├── api.py                          # FastAPI service
├── demo1.py                        # Demo 1: happy path for the walkthrough video
├── demo2.py                        # Demo 2: the same four use cases failing safely
├── Dockerfile  .dockerignore
├── data/documents/                 # 34 corporate docs (PDF, DOCX, MD, TXT) + manifest.json (the only data folder)
├── evals/
│   ├── eval_dataset.json           # 55 eval questions (33 answerable, 14 permission traps, 8 unanswerable)
│   ├── thresholds.json             # CI regression thresholds (0.0 permission leak rate required)
│   ├── run_evals.py                # Evaluation runner + Markdown/JSON reporting
│   └── results/                    # Generated eval artifacts (metrics_summary.md, traces/)
├── notebooks/
│   └── 01_experiments.ipynb        # Chunking, retrieval, reranking, and failure-analysis notebook
├── scripts/
│   ├── cli.py                      # Shared argparse/logging helpers for the scripts
│   ├── generate_dataset.py         # Reproducible 34-document corpus generator
│   ├── extra_corpus.py             # Definitions of the 10 additional documents
│   └── build_notebook.py           # Reproducible notebook builder
├── tests/                          # 279 tests: fs_tools, chunking/access, retrieval, qa_engine,
│                                   #   evals, api, infra static checks, extra data and demos, end-to-end suite
├── fs_tools.py                     # Safe filesystem document discovery and format-aware parsers
├── rag_pipeline.py                 # Part A: ingestion, structural chunking, metadata/RBAC, hybrid search
├── qa_engine.py                    # Part B: cited Q&A, refusal guards, OpenAI/local synthesis, tracing
├── pyproject.toml
└── requirements.txt
```

---

## Quick Start

### 1. Set Up Environment

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

*(Optional)* To generate answers with OpenAI instead of the built-in Cross-Encoder grounded synthesizer, set `OPENAI_API_KEY` in your environment. Both modes enforce the exact same permission-filtered retrieval, citation mapping, and tracing pipeline.

### 2. Ingest Company Documents

Generate (or verify) the 34-document dataset and build the persistent ChromaDB + BM25 hybrid index:

```bash
python -m scripts.generate_dataset
python rag_pipeline.py --ingest --docs data/documents --persist .rag_index
```

Every chunk stores six required metadata fields (`doc_id`, `title`, `department`, `sensitivity`, `allowed_roles`, `last_updated`) plus `chunk_id` and hierarchical `heading_path` (for example, `Travel Policy > Meals`). Any document with missing or incomplete access rules (`hr_exec_succession.txt`) automatically defaults to `sensitivity="restricted"` and `allowed_roles=["exec"]`.

### 3. Ask Questions (Role-Based Access Control + Citations + Tracing)

Ask as an `employee`:

```bash
python qa_engine.py --question "What is the daily meal limit when travelling?" --role employee --show-trace
```

Example output:

```json
{
  "question": "What is the daily meal limit when travelling?",
  "user_role": "employee",
  "answer": "Meal Category: Combined Daily Meal Limit; Guideline Cap: $75 per day; Receipt Required: Itemized above $25 [1]. Employees can claim up to $75 per day for meals while travelling on business [1].",
  "citations": [
    {
      "ref": 1,
      "doc_id": "hr_travel_policy",
      "title": "Travel and Expense Policy",
      "chunk_id": "hr_travel_policy:4",
      "excerpt": "..."
    }
  ],
  "grounded": true,
  "trace_id": "tr_f57ddb"
}
```

Ask a restricted financial question as an `intern` vs. `finance_manager`:

```bash
python qa_engine.py --question "What was Q3 revenue?" --role intern
python qa_engine.py --question "What was Q3 revenue?" --role finance_manager
```

- For `intern`, ChromaDB (`where={"allowed_roles": {"$contains": "intern"}}`) and BM25 pre-filtering exclude `fin_q3_revenue_report` before any prompt is constructed, returning the neutral refusal `"I don't have enough information to answer that."` (`grounded: false`, `citations: []`) without revealing that a restricted document exists.
- For `finance_manager`, the engine returns `$48.6 million` cited to `fin_q3_revenue_report`.

Every answer writes a complete JSON trace under `traces/<trace_id>.json` containing the question, user role, applied access filters, retrieved chunks with semantic/keyword/RRF scores, exact prompt sent to the model, final answer, citations, and per-stage latency breakdown.

### 4. Run as an HTTP service

```bash
uvicorn api:app --port 8000
curl -X POST localhost:8000/ask -H "Content-Type: application/json" \
  -d '{"question":"What was Q3 revenue?","user_role":"finance_manager"}'
```

Or `docker build -t rag-qa .`. Endpoints, auth and configuration: [docs/api.md](docs/api.md).

> The API trusts the `user_role` it is given. In production put it behind a gateway that derives the role from an authenticated identity ([docs/security-rbac.md](docs/security-rbac.md)).

---

## Deploy to Azure

```text
Resource group
├── Virtual network ── Container Apps environment ── Container App (managed identity)
├── Container Registry   (AcrPull)
├── Key Vault            (API key, Secrets User)
├── Storage account      (Azure Files: documents read-only, traces read-write)
└── Log Analytics + metric alerts
```

```bash
cd infra/bootstrap && terraform init && terraform apply         # once: remote state
cd .. && terraform init -backend-config=envs/dev.backend.hcl
terraform apply -var-file=envs/dev.tfvars                        # base infra, deploy_app=false
# push an image (app-deploy workflow or `az acr build`), then:
terraform apply -var-file=envs/dev.tfvars -var deploy_app=true -var container_image=<acr>.azurecr.io/rag-qa:<tag>
```

The two-phase apply exists because the app needs an image from the registry that the same configuration creates. Full steps, rollback and key rotation: [docs/deployment-runbook.md](docs/deployment-runbook.md). Module reference: [docs/infrastructure.md](docs/infrastructure.md).

**Pipelines** (GitHub Actions, OIDC, no stored Azure credentials): `terraform-ci` validates and plans on PRs, `terraform-deploy` applies a reviewed plan behind an environment approval, `app-deploy` runs tests and the strict eval before building and rolling out an image tagged with the commit SHA. Setup: [docs/cicd.md](docs/cicd.md).

---

## Testing & CI Evaluation Suite

Run all 279 tests (offline, no Azure or API keys needed):

```bash
pytest -v
pytest tests/test_infra_static.py   # Terraform / workflow / Dockerfile checks only
```

Infra code is also checked with `terraform fmt -check` and `terraform validate` in CI. Suite details: [docs/testing.md](docs/testing.md).

Run the full 34-question evaluation suite with strict CI gates (exits non-zero if any metric drops below threshold or a single permission leak occurs):

```bash
python evals/run_evals.py --docs data/documents --dataset evals/eval_dataset.json --thresholds evals/thresholds.json --strict
```

### Observed Performance Metrics (`structural` + `hybrid` RRF, `K=5`, 55 eval questions)

| Metric | Measured Value | CI Threshold | Status |
| --- | --- | --- | --- |
| Recall@5 | 1.0000 | >= 0.90 | PASS |
| MRR | 1.0000 | >= 0.85 | PASS |
| Answer Correctness | 1.0000 | >= 0.95 | PASS |
| Citation Accuracy | 1.0000 | >= 0.98 | PASS |
| Faithfulness | 1.0000 | >= 0.95 | PASS |
| Permission Leak Rate | 0.0000 (0 leaks) | == 0.00 | PASS |
| End-to-End Latency (p50 / p95) | 135.1 ms / 277.0 ms | p95 <= 2000 ms | PASS |

### Per-Stage Latency Breakdown (ms)

| Stage | p50 (ms) | p95 (ms) |
| --- | ---: | ---: |
| `embed_query_ms` | 8.95 | 11.56 |
| `semantic_search_ms` | 2.77 | 3.56 |
| `bm25_search_ms` | 0.30 | 0.50 |
| `fusion_ms` | 0.03 | 0.05 |
| `rerank_ms` | 0.00 | 0.00 |
| `total_retrieval_ms` | 12.21 | 15.20 |
| `prompt_build_ms` | 0.01 | 0.01 |
| `generation_ms` | 123.02 | 264.78 |
| `total_ms` | 135.07 | 277.03 |

---

## Experiments Notebook

See [notebooks/01_experiments.ipynb](notebooks/01_experiments.ipynb) for the executed experiments comparing:
1. Structure-aware chunking vs. fixed-size chunking (`240` chars / `40` overlap)
2. Semantic-only vs. Keyword-only (BM25) vs. Hybrid (RRF) search on `Recall@5` & `MRR`
3. Optional Cross-Encoder reranking (`cross-encoder/ms-marco-MiniLM-L-6-v2`) accuracy vs. latency trade-off
4. Failure analysis from our own evals (near-miss `Q4 2026` / `bereavement leave` traps and wrapped PDF prose splits) and verified fixes

---

## Demo Walkthrough Checklist (for 3–4 Minute Demo Video)

Run everything in one go with the scripted demo (details in [docs/demo.md](docs/demo.md)):

```bash
python demo1.py           # happy path; press Enter between scenes, add --auto to skip pauses
python demo2.py           # failure cases for the same four use cases
```

Or run the steps by hand:

1. **Role contrast (`intern` vs. `finance_manager`):**
   ```bash
   python qa_engine.py --question "What was Q3 revenue?" --role intern
   python qa_engine.py --question "What was Q3 revenue?" --role finance_manager
   ```
2. **Cited answer with full trace:**
   ```bash
   python qa_engine.py --question "What is the daily meal limit when travelling?" --role employee --show-trace
   ```
3. **Quality/Safety regression caught by CI:**
   Pass `--strategy fixed` (which splits sections/tables mid-block and drops below the `>= 0.95` Answer Correctness and `>= 0.98` Citation Accuracy gates):
   ```bash
   python evals/run_evals.py --strategy fixed --strict
   ```
   Verify the CLI prints `CI GATE FAILED` and exits with status `1`. You can also demonstrate an RBAC leak regression by inspecting `test_leak_detector_catches_simulated_leak` in `tests/test_rag_system.py`.
4. **Metrics table:** Show `evals/results/metrics_summary.md` and `notebooks/01_experiments.ipynb`.
