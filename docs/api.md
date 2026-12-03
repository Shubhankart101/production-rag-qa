# HTTP API

Implemented in [api.py](../api.py) with FastAPI. Interactive docs are served at `/docs` when running locally.

## Run locally

```powershell
pip install -r requirements.txt
$env:RAG_DOCS_DIR = "data/documents"
uvicorn api:app --host 0.0.0.0 --port 8000
```

Or with Docker:

```powershell
docker build -t rag-qa .
docker run --rm -p 8000:8000 -v ${PWD}/data/documents:/mnt/data/documents:ro rag-qa
```

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `RAG_DOCS_DIR` | `data/documents` (`/mnt/data/documents` in the image) | Documents to ingest |
| `RAG_INDEX_DIR` | unset (in-memory) | Persist the Chroma index and BM25 store |
| `RAG_TRACES_DIR` | unset (memory only) | Where traces are written |
| `API_KEY` | unset (no auth) | Require `X-API-Key` on `/ask` and `/traces` |
| `ENABLE_TRACE_ENDPOINT` | `false` | Expose `/traces/{id}` |
| `OPENAI_API_KEY` | unset | Use OpenAI instead of the local synthesizer |

The engine is built lazily on the first `/readyz` or `/ask` call, guarded by a lock so concurrent first requests build it once.

## Endpoints

### `GET /healthz`
Liveness. Never builds the engine. `200 {"status": "ok"}`.

### `GET /readyz`
Readiness. Builds the index on first call (can take tens of seconds) and returns `200 {"status": "ready", "chunks_indexed": N}`.

### `POST /ask`

```json
{ "question": "What is the daily meal limit when travelling?", "user_role": "employee" }
```

```json
{
  "question": "...",
  "user_role": "employee",
  "answer": "... $75 per day ... [1].",
  "citations": [{ "ref": 1, "doc_id": "hr_travel_policy", "title": "Travel and Expense Policy", "chunk_id": "hr_travel_policy:4", "excerpt": "..." }],
  "grounded": true,
  "trace_id": "tr_f57ddb"
}
```

When no authorised evidence supports an answer: `grounded=false`, `citations=[]`, and `answer` is `I don't have enough information to answer that.`

| Status | When |
| --- | --- |
| 200 | Answer or refusal |
| 401 | `API_KEY` set and header missing or wrong |
| 422 | Missing fields, empty strings, question over 2000 chars, role over 64 chars |

### `GET /traces/{trace_id}`
Only when `ENABLE_TRACE_ENDPOINT=true`. `404` otherwise, for malformed IDs, and for unknown traces. Requires the API key when one is configured.

## Example

```powershell
curl -s -X POST http://localhost:8000/ask -H "Content-Type: application/json" -H "X-API-Key: $env:API_KEY" -d '{\"question\":\"What was Q3 revenue?\",\"user_role\":\"finance_manager\"}'
```

## Probes in Azure

| Probe | Path | Notes |
| --- | --- | --- |
| Startup | `/healthz` | up to 30 x 5 s |
| Liveness | `/healthz` | every 30 s |
| Readiness | `/readyz` | 60 s timeout, builds the index |

See [security-rbac.md](security-rbac.md) for the role-trust caveat.
