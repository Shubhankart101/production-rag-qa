# Tracing and Observability

## Trace record

Each call to `answer_question` writes `traces/<trace_id>.json` and appends one line to `traces/traces.jsonl`. IDs look like `tr_a1b2c3`.

| Field | Meaning |
| --- | --- |
| `trace_id`, `timestamp` | Identity and UTC time |
| `question`, `user_role` | Inputs |
| `access_filters_applied` | `vector_where` and `bm25_pre_filter` actually used |
| `retrieved_chunks[]` | rank, chunk_id, doc_id, title, department, sensitivity, heading_path, `semantic_score`, `keyword_score`, `rrf_score`, `rerank_score`, excerpt |
| `prompt_sent_to_model` | Exact prompt text |
| `final_answer`, `citations`, `grounded` | Output |
| `latency_ms` | Retrieval stages plus `prompt_build_ms`, `generation_ms`, `total_ms` |

Traces only ever contain content the caller was authorised to see.

## Reading a trace

```powershell
python qa_engine.py --question "What was Q3 revenue?" --role intern --show-trace
```

Check, in order: `access_filters_applied` (was the right role filtered?), `retrieved_chunks` (right documents?), `prompt_sent_to_model` (right context?), `grounded`.

## In Azure

| Signal | Where |
| --- | --- |
| Container stdout/stderr, uvicorn access logs | Log Analytics (`ContainerAppConsoleLogs_CL`, `ContainerAppSystemLogs_CL`) |
| Traces | Azure Files share `traces`, mounted at `/mnt/data/traces` |
| Platform metrics | Container Apps metrics (`Requests`, `RestartCount`, CPU, memory) |

Example Log Analytics query for recent errors:

```kusto
ContainerAppConsoleLogs_CL
| where ContainerAppName_s == "ragqa-prod-api" and Log_s has_any ("ERROR", "Traceback")
| order by TimeGenerated desc
| take 50
```

## Alerts

Created by the `alerts` module when `deploy_app = true` and `alert_emails` is non-empty.

| Alert | Condition | Severity |
| --- | --- | --- |
| `<prefix>-5xx` | More than `error_5xx_threshold` (default 10) 5xx responses in 5 minutes | 2 |
| `<prefix>-restarts` | `RestartCount` above `restart_threshold` (default 3) in 15 minutes | 2 |

Both notify an action group by email.

## Not yet instrumented

The service does not emit OpenTelemetry or Application Insights telemetry, so no Application Insights resource is provisioned. Add the exporter first, then add the resource.
