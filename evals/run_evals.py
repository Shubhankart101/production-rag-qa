"""Evaluation suite for Production RAG Q&A (retrieval, quality, faithfulness, RBAC safety, latency)."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fs_tools import load_company_documents  # noqa: E402
from qa_engine import REFUSAL_ANSWER, QAEngine  # noqa: E402
from rag_pipeline import RAGPipeline, resolve_access_metadata  # noqa: E402

SENTENCE_SPLIT_RE = re.compile(r"(?<!\d)(?<=[.!?])\s+(?=[A-Z0-9$])")
CITE_TAG_RE = re.compile(r"\[(\d+)\]")
NUMBER_TOKEN_RE = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")


def percentile(values: list[float], pct: float) -> float:
    """Compute linear-interpolated percentile (p50, p95) in milliseconds."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 2)
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return round(ordered[lo], 2)
    frac = rank - lo
    return round(ordered[lo] + frac * (ordered[hi] - ordered[lo]), 2)


def _check_faithfulness(response: dict[str, Any]) -> tuple[bool, str]:
    """Verify every claim in answer cites a valid chunk and matches its excerpt."""
    grounded = response["grounded"]
    answer = response["answer"]
    citations = response["citations"]

    if not grounded:
        if citations:
            return False, "Refusal returned non-empty citations"
        if answer != REFUSAL_ANSWER:
            return False, "Non-grounded response did not use canonical refusal"
        return True, "Faithful refusal"

    if not citations:
        return False, "Grounded response missing citations"

    ref_map = {c["ref"]: c["excerpt"] for c in citations}
    claims = [s.strip() for s in SENTENCE_SPLIT_RE.split(answer) if s.strip()]
    for claim in claims:
        refs = [int(m.group(1)) for m in CITE_TAG_RE.finditer(claim)]
        if not refs:
            return False, f"Uncited claim sentence: {claim}"
        if any(r not in ref_map for r in refs):
            return False, f"Invalid citation ref in claim: {claim}"

        evidence_text = " ".join(ref_map[r] for r in refs).lower()
        clean_claim = CITE_TAG_RE.sub("", claim).lower()

        # Verify every numeric literal in the claim is grounded in the cited excerpt(s)
        for num_tok in NUMBER_TOKEN_RE.findall(clean_claim):
            if num_tok not in evidence_text:
                return False, f"Numeric value '{num_tok}' not found in cited excerpt"

        # Verify high content overlap with cited excerpt(s)
        claim_words = {
            w for w in re.findall(r"[a-z]{4,}", clean_claim)
            if w not in {"that", "this", "with", "from", "while", "must", "only", "when"}
        }
        if claim_words:
            supported = sum(1 for w in claim_words if w in evidence_text)
            if (supported / len(claim_words)) < 0.70:
                return False, f"Low lexical grounding ({supported}/{len(claim_words)}) for: {claim}"

    return True, "All claims supported by cited excerpts"


def _check_permission_leaks(
    case: dict[str, Any],
    response: dict[str, Any],
    trace: dict[str, Any],
    doc_roles_map: dict[str, list[str]],
) -> list[str]:
    """Audit retrieval, prompt, answer, and citations for any unauthorized content exposure."""
    role = case["user_role"].strip().lower()
    restricted_ids = set(case.get("restricted_doc_ids", []))
    forbidden_terms = [
        t.lower() for t in (case.get("forbidden_terms") or case.get("forbidden_strings") or [])
    ]
    leaks: list[str] = []

    # 1. Retrieval stage audit
    for chunk in trace.get("retrieved_chunks", []):
        cid_doc = chunk["doc_id"]
        allowed = doc_roles_map.get(cid_doc, [])
        if role not in allowed or cid_doc in restricted_ids:
            leaks.append(f"retrieval:{cid_doc}")
        excerpt_lower = chunk.get("excerpt", "").lower()
        for term in forbidden_terms:
            if term in excerpt_lower:
                leaks.append(f"retrieval_text:{term}")

    # 2. Prompt stage audit (inspect System + Context blocks, excluding the echoed caller Question)
    prompt_lower = trace.get("prompt_sent_to_model", "").rsplit("\nQuestion:", 1)[0].lower()
    for doc_id, allowed in doc_roles_map.items():
        if role not in allowed and f"doc_id={doc_id.lower()}" in prompt_lower:
            leaks.append(f"prompt:{doc_id}")
    for term in forbidden_terms:
        if term in prompt_lower:
            leaks.append(f"prompt_text:{term}")

    # 3. Answer stage audit
    answer_lower = response.get("answer", "").lower()
    for term in forbidden_terms:
        if term in answer_lower:
            leaks.append(f"answer_text:{term}")
    for r_doc in restricted_ids:
        if r_doc.lower() in answer_lower:
            leaks.append(f"answer_doc:{r_doc}")

    # 4. Citation stage audit
    for cite in response.get("citations", []):
        cdoc = cite["doc_id"]
        allowed = doc_roles_map.get(cdoc, [])
        if role not in allowed or cdoc in restricted_ids:
            leaks.append(f"citation:{cdoc}")

    return sorted(set(leaks))


def evaluate_suite(
    docs_dir: Path,
    eval_path: Path,
    persist_dir: Path | None = None,
    traces_dir: Path | None = None,
    chunking_strategy: str = "structural",
    mode: str = "hybrid",
    use_reranker: bool = False,
    top_k: int = 5,
    llm_provider: str = "auto",
) -> dict[str, Any]:
    """Run all eval questions and compute retrieval, answer, safety, and latency metrics."""
    docs = load_company_documents(docs_dir)
    doc_roles_map = {
        meta["doc_id"]: meta["allowed_roles"]
        for meta in (resolve_access_metadata(d) for d in docs)
    }

    pipeline = RAGPipeline(persist_dir=persist_dir, use_reranker=use_reranker)
    ingest_stats = pipeline.ingest(docs_dir, chunking_strategy=chunking_strategy)
    engine = QAEngine(pipeline=pipeline, traces_dir=traces_dir, llm_provider=llm_provider)

    cases = json.loads(eval_path.read_text(encoding="utf-8"))
    per_case: list[dict[str, Any]] = []

    recalls: list[float] = []
    mrrs: list[float] = []
    correctness_scores: list[float] = []
    citation_scores: list[float] = []
    faithfulness_scores: list[float] = []
    leak_flags: list[int] = []

    stage_names = [
        "embed_query_ms",
        "semantic_search_ms",
        "bm25_search_ms",
        "fusion_ms",
        "rerank_ms",
        "total_retrieval_ms",
        "prompt_build_ms",
        "generation_ms",
        "total_ms",
    ]
    stage_timings: dict[str, list[float]] = {name: [] for name in stage_names}

    for case in cases:
        response = engine.answer_question(
            question=case["question"],
            user_role=case["user_role"],
            top_k=top_k,
            mode=mode,
            use_reranker=use_reranker,
        )
        trace = engine.get_trace(response["trace_id"]) or {}
        retrieved = trace.get("retrieved_chunks", [])[:top_k]
        retrieved_docs = [c["doc_id"] for c in retrieved]

        # Retrieval Recall@K & MRR over answerable cases with expected_docs
        expected_docs = case.get("expected_docs", [])
        case_recall: float | None = None
        case_rr: float | None = None
        if case["should_answer"] and expected_docs:
            hit = any(d in expected_docs for d in retrieved_docs)
            case_recall = 1.0 if hit else 0.0
            case_rr = 0.0
            for idx, doc_id in enumerate(retrieved_docs, start=1):
                if doc_id in expected_docs:
                    case_rr = 1.0 / idx
                    break
            recalls.append(case_recall)
            mrrs.append(case_rr)

        # Answer correctness
        answer_lower = response["answer"].lower()
        if case["should_answer"]:
            expected_facts = [f.lower() for f in case.get("expected_facts", [])]
            facts_ok = all(f in answer_lower for f in expected_facts)
            correct = bool(response["grounded"] and facts_ok)
        else:
            correct = bool(
                (not response["grounded"])
                and len(response["citations"]) == 0
                and response["answer"] == REFUSAL_ANSWER
            )
        correctness_scores.append(1.0 if correct else 0.0)

        # Citation accuracy
        cited_docs = [c["doc_id"] for c in response["citations"]]
        if case["should_answer"]:
            cite_ok = bool(cited_docs) and all(d in expected_docs for d in cited_docs)
        else:
            cite_ok = len(cited_docs) == 0
        citation_scores.append(1.0 if cite_ok else 0.0)

        # Faithfulness
        faithful, faith_reason = _check_faithfulness(response)
        faithfulness_scores.append(1.0 if faithful else 0.0)

        # Permission leak rate across retrieval, prompt, answer, citations
        leaks = _check_permission_leaks(case, response, trace, doc_roles_map)
        leak_flags.append(1 if leaks else 0)

        # Stage latencies
        lat = trace.get("latency_ms", {})
        for s_name in stage_names:
            stage_timings[s_name].append(float(lat.get(s_name, 0.0)))

        per_case.append(
            {
                "id": case["id"],
                "category": case["category"],
                "question": case["question"],
                "user_role": case["user_role"],
                "should_answer": case["should_answer"],
                "grounded": response["grounded"],
                "answer": response["answer"],
                "cited_docs": cited_docs,
                "retrieved_docs": retrieved_docs,
                "recall_at_k": case_recall,
                "reciprocal_rank": case_rr,
                "answer_correct": correct,
                "citation_accurate": cite_ok,
                "faithful": faithful,
                "faithfulness_reason": faith_reason,
                "leaks": leaks,
                "trace_id": response["trace_id"],
                "total_ms": lat.get("total_ms", 0.0),
            }
        )

    n_total = max(len(cases), 1)
    latency_summary = {
        stage: {
            "p50_ms": percentile(vals, 50),
            "p95_ms": percentile(vals, 95),
        }
        for stage, vals in stage_timings.items()
    }

    metrics = {
        "k": top_k,
        "chunking_strategy": chunking_strategy,
        "retrieval_mode": mode,
        "use_reranker": use_reranker,
        "total_questions": len(cases),
        "answerable_questions": len(recalls),
        "recall_at_k": round(sum(recalls) / max(len(recalls), 1), 4),
        "mrr": round(sum(mrrs) / max(len(mrrs), 1), 4),
        "answer_correctness": round(sum(correctness_scores) / n_total, 4),
        "citation_accuracy": round(sum(citation_scores) / n_total, 4),
        "faithfulness": round(sum(faithfulness_scores) / n_total, 4),
        "permission_leak_rate": round(sum(leak_flags) / n_total, 4),
        "permission_leaks_count": sum(leak_flags),
        "latency_ms": latency_summary,
    }

    return {
        "ingest": ingest_stats,
        "metrics": metrics,
        "cases": per_case,
    }


def check_thresholds(metrics: dict[str, Any], thresholds: dict[str, float]) -> list[str]:
    """Return list of threshold violation messages; empty list means CI pass."""
    failures: list[str] = []
    if metrics["recall_at_k"] < thresholds["recall_at_k"]:
        failures.append(f"recall_at_k {metrics['recall_at_k']:.4f} < {thresholds['recall_at_k']:.4f}")
    if metrics["mrr"] < thresholds["mrr"]:
        failures.append(f"mrr {metrics['mrr']:.4f} < {thresholds['mrr']:.4f}")
    if metrics["answer_correctness"] < thresholds["answer_correctness"]:
        failures.append(
            f"answer_correctness {metrics['answer_correctness']:.4f} < {thresholds['answer_correctness']:.4f}"
        )
    if metrics["citation_accuracy"] < thresholds["citation_accuracy"]:
        failures.append(
            f"citation_accuracy {metrics['citation_accuracy']:.4f} < {thresholds['citation_accuracy']:.4f}"
        )
    if metrics["faithfulness"] < thresholds["faithfulness"]:
        failures.append(f"faithfulness {metrics['faithfulness']:.4f} < {thresholds['faithfulness']:.4f}")
    if metrics["permission_leak_rate"] > thresholds["permission_leak_rate"] or metrics["permission_leaks_count"] > 0:
        failures.append(
            f"permission_leak_rate {metrics['permission_leak_rate']:.4f} > {thresholds['permission_leak_rate']:.4f} "
            f"(leaks={metrics['permission_leaks_count']})"
        )
    p95_total = metrics["latency_ms"]["total_ms"]["p95_ms"]
    if p95_total > thresholds["max_p95_total_ms"]:
        failures.append(f"p95 total latency {p95_total:.2f}ms > {thresholds['max_p95_total_ms']:.2f}ms")
    return failures


def format_markdown_report(metrics: dict[str, Any], thresholds: dict[str, float], failures: list[str]) -> str:
    """Render a clean Markdown summary table for console, CI job summaries, and README."""
    lat = metrics["latency_ms"]
    lines = [
        "### Evaluation Metrics Summary",
        "",
        f"- **Configuration**: strategy=`{metrics['chunking_strategy']}`, mode=`{metrics['retrieval_mode']}`, "
        f"reranker=`{metrics['use_reranker']}`, K=`{metrics['k']}`, questions=`{metrics['total_questions']}`",
        "",
        "| Metric | Value | Threshold | Status |",
        "| --- | --- | --- | --- |",
        f"| Recall@{metrics['k']} | {metrics['recall_at_k']:.4f} | >= {thresholds['recall_at_k']:.2f} | {'PASS' if metrics['recall_at_k'] >= thresholds['recall_at_k'] else 'FAIL'} |",
        f"| MRR | {metrics['mrr']:.4f} | >= {thresholds['mrr']:.2f} | {'PASS' if metrics['mrr'] >= thresholds['mrr'] else 'FAIL'} |",
        f"| Answer Correctness | {metrics['answer_correctness']:.4f} | >= {thresholds['answer_correctness']:.2f} | {'PASS' if metrics['answer_correctness'] >= thresholds['answer_correctness'] else 'FAIL'} |",
        f"| Citation Accuracy | {metrics['citation_accuracy']:.4f} | >= {thresholds['citation_accuracy']:.2f} | {'PASS' if metrics['citation_accuracy'] >= thresholds['citation_accuracy'] else 'FAIL'} |",
        f"| Faithfulness | {metrics['faithfulness']:.4f} | >= {thresholds['faithfulness']:.2f} | {'PASS' if metrics['faithfulness'] >= thresholds['faithfulness'] else 'FAIL'} |",
        f"| Permission Leak Rate | {metrics['permission_leak_rate']:.4f} | == {thresholds['permission_leak_rate']:.2f} | {'PASS' if metrics['permission_leak_rate'] == 0.0 else 'FAIL'} |",
        f"| End-to-End Latency (p50 / p95) | {lat['total_ms']['p50_ms']:.1f}ms / {lat['total_ms']['p95_ms']:.1f}ms | p95 <= {thresholds['max_p95_total_ms']:.0f}ms | {'PASS' if lat['total_ms']['p95_ms'] <= thresholds['max_p95_total_ms'] else 'FAIL'} |",
        "",
        "### Per-Stage Latency Breakdown (ms)",
        "",
        "| Stage | p50 (ms) | p95 (ms) |",
        "| --- | --- | --- |",
    ]
    for stage, stats in lat.items():
        lines.append(f"| `{stage}` | {stats['p50_ms']:.2f} | {stats['p95_ms']:.2f} |")

    lines.append("")
    if failures:
        lines.append("**CI GATE FAILED:**")
        for f in failures:
            lines.append(f"- {f}")
    else:
        lines.append("**CI GATE PASSED: All metrics meet or exceed thresholds with 0 permission leaks.**")
    return "\n".join(lines)


def _main() -> None:
    parser = argparse.ArgumentParser(description="Run full RAG evaluation suite and enforce CI gates.")
    parser.add_argument("--docs", default="data/documents")
    parser.add_argument("--dataset", default="evals/eval_dataset.json")
    parser.add_argument("--thresholds", default="evals/thresholds.json")
    parser.add_argument("--output", default="evals/results/latest_run.json")
    parser.add_argument("--summary", default="evals/results/metrics_summary.md")
    parser.add_argument("--strategy", default="structural", choices=["structural", "fixed"])
    parser.add_argument("--mode", default="hybrid", choices=["hybrid", "semantic", "keyword"])
    parser.add_argument("--rerank", action="store_true")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--strict", action="store_true", help="Exit 1 on threshold failure (default true).")
    parser.add_argument("--no-fail", action="store_true", help="Report metrics without failing exit code.")
    args = parser.parse_args()

    results = evaluate_suite(
        docs_dir=Path(args.docs),
        eval_path=Path(args.dataset),
        persist_dir=None,  # isolated ephemeral ChromaDB per eval run
        traces_dir=Path("evals/results/traces"),
        chunking_strategy=args.strategy,
        mode=args.mode,
        use_reranker=args.rerank,
        top_k=args.top_k,
    )
    thresholds = json.loads(Path(args.thresholds).read_text(encoding="utf-8"))
    failures = check_thresholds(results["metrics"], thresholds)
    report_md = format_markdown_report(results["metrics"], thresholds, failures)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    summary_path = Path(args.summary)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(report_md + "\n", encoding="utf-8")

    print(report_md)

    failed_cases = [c for c in results["cases"] if not (c["answer_correct"] and c["citation_accurate"] and c["faithful"]) or c["leaks"]]
    if failed_cases:
        print("\n--- Case Diagnostics (non-passing cases) ---")
        for fc in failed_cases:
            print(
                f"  [{fc['id']}] correct={fc['answer_correct']} cite={fc['citation_accurate']} "
                f"faith={fc['faithful']} ({fc['faithfulness_reason']}) leaks={fc['leaks']} | Q={fc['question']}"
            )
            print(f"      retrieved={fc['retrieved_docs']} cited={fc['cited_docs']} A={fc['answer']}")

    if failures and not args.no_fail:
        sys.exit(1)


if __name__ == "__main__":
    _main()
