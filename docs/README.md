# Documentation Index

| Document | What it covers |
| --- | --- |
| [architecture.md](architecture.md) | System components, request flow, design decisions and trade-offs |
| [ingestion-and-chunking.md](ingestion-and-chunking.md) | Parsers, metadata, structural chunking, PDF table reconstruction |
| [retrieval.md](retrieval.md) | Hybrid BM25 + vector search, RRF, reranking, tuning |
| [security-rbac.md](security-rbac.md) | Access-control model, fail-closed defaults, threat model |
| [tracing-and-observability.md](tracing-and-observability.md) | Trace schema, logs, alerts |
| [evaluation.md](evaluation.md) | Eval dataset, metrics, thresholds, CI gate |
| [api.md](api.md) | HTTP endpoints, auth, errors, configuration |
| [infrastructure.md](infrastructure.md) | Terraform modules, variables, environments, state |
| [cicd.md](cicd.md) | GitHub Actions pipelines, required secrets, OIDC setup |
| [deployment-runbook.md](deployment-runbook.md) | Step-by-step first deploy, updates, rollback, teardown |
| [testing.md](testing.md) | Test layout, how to run, what each suite proves |
| [demo.md](demo.md) | `demo1.py` (happy path) and `demo2.py` (failure cases) for the walkthrough video |
| [troubleshooting.md](troubleshooting.md) | Symptoms, causes and fixes |

Start with [architecture.md](architecture.md) for the big picture, or [deployment-runbook.md](deployment-runbook.md) if you want to ship it.
