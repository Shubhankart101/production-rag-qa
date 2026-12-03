# Architecture

## Goals

1. Answer questions about company documents with **citations** to the exact source chunk.
2. Never expose content to a caller whose role is not allowed to see it, including through prompts, traces and refusals.
3. Refuse rather than guess when the evidence is missing.
4. Be measurable: every change is gated by an evaluation suite.
5. Be deployable: a container image and Terraform for Azure.

## Components

```mermaid
flowchart LR
    Client -->|POST /ask| API[FastAPI api.py]
    API --> QA[QAEngine qa_engine.py]
    QA --> RET[RAGPipeline.retrieve]
    RET --> VEC[(ChromaDB vectors)]
    RET --> BM[(BM25 index)]
    QA --> SYN[Grounded synthesizer or injected LLM]
    QA --> TR[(Trace JSON)]
    DOCS[(Documents: PDF, DOCX, MD, TXT)] -->|ingest| ING[fs_tools + chunking]
    ING --> VEC
    ING --> BM
```

| Module | Responsibility |
| --- | --- |
| [fs_tools.py](../fs_tools.py) | Safe file discovery (path-traversal guard), format parsers, manifest and frontmatter loading |
| [rag_pipeline.py](../rag_pipeline.py) | Access metadata resolution, structural chunking, embedding, hybrid retrieval with RBAC |
| [qa_engine.py](../qa_engine.py) | Prompt building, grounded answer synthesis, citation mapping, refusal, tracing |
| [api.py](../api.py) | HTTP surface, API-key auth, health probes |
| [evals/run_evals.py](../evals/run_evals.py) | Metrics, leak detector, CI threshold gate |

## Request flow

1. **Retrieve with RBAC.** The caller's role is normalised and used as a filter inside the vector query (`where allowed_roles contains role`) and as a pre-filter on BM25 candidates. Unauthorised chunks are never scored.
2. **Defence in depth.** `QAEngine.answer_question` re-checks every returned chunk and raises `PermissionError` if one is not allowed for the role.
3. **Prompt.** Only authorised chunks are numbered `[1]..[K]` into the prompt.
4. **Generate.**
   - Default: a local grounded synthesizer picks atomic evidence units with a cross-encoder and guards (identifier match, content-token overlap, minimum score).
   - Optional: an injected `llm_fn`, or OpenAI when `OPENAI_API_KEY` is set. Output without valid `[n]` markers is refused.
5. **Trace.** Everything above is written to `traces/<trace_id>.json` and appended to `traces.jsonl`.

## Key design decisions

| Decision | Reason | Trade-off |
| --- | --- | --- |
| RBAC inside retrieval, not after | Unauthorised text never reaches ranking, prompt or logs | Slightly more complex index metadata |
| Fail closed on missing metadata | A forgotten label must not publish a document | Unlabelled docs are invisible to everyone but `exec` |
| Hybrid BM25 + vectors with RRF | Identifiers like `SEV-1` need lexical match; paraphrases need semantics | Two indexes to maintain |
| Structure-aware chunking | Tables and headed sections stay intact, giving precise citations | Needs per-format parsers |
| Local grounded synthesizer by default | Deterministic, free, testable in CI without API keys | Less fluent than a hosted LLM |
| Ephemeral index in the container | ChromaDB on SMB file shares has locking problems | Index is rebuilt on each cold start |
| Documents on Azure Files, read-only | Content updates without rebuilding the image | Needs a share upload step |

## Deployment topology (Azure)

```mermaid
flowchart TB
    subgraph RG[Resource group]
        ACR[Container Registry]
        KV[Key Vault: API key]
        ST[Storage: documents + traces shares]
        LAW[Log Analytics]
        subgraph VNET[Virtual network]
            CAE[Container Apps environment]
            APP[Container App rag-qa]
        end
    end
    CAE --> LAW
    APP -->|managed identity AcrPull| ACR
    APP -->|managed identity Secrets User| KV
    APP -->|mounts| ST
```

See [infrastructure.md](infrastructure.md) for module details.

## Out of scope

- Azure OpenAI. The code path uses the public OpenAI client, so no Azure OpenAI resource is provisioned. Add one together with an `AzureOpenAI` client if you adopt it.
- Per-user identity. Roles are supplied by the caller; put the API behind your identity provider or gateway and map identities to roles there.
