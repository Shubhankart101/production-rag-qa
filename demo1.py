"""Demo 1 - the happy path: everything works as designed.

Run:  python demo1.py            (interactive: press Enter between scenes)
      python demo1.py --auto     (no pauses, e.g. for CI or a quick check)
      python demo1.py --skip-eval  (skip the slower CI-gate scene)

Scenes: 1) RBAC contrast  2) cited answer + trace  3) hybrid vs keyword retrieval
        4) CI gate catching a chunking regression.
See demo2.py for the matching failure scenarios.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from qa_engine import QAEngine
from rag_pipeline import RAGPipeline

ROOT = Path(__file__).resolve().parent
DOCS_DIR = ROOT / "data" / "documents"
INDEX_DIR = ROOT / ".rag_index"
TRACES_DIR = ROOT / "traces"

try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass


def banner(title: str) -> None:
    print("\n" + "=" * 78)
    print(f"  {title}")
    print("=" * 78)


def pause(auto: bool) -> None:
    if not auto:
        input("\n[Enter] to continue... ")


def index_is_current() -> bool:
    """True when the persisted index covers exactly the documents listed in the manifest."""
    store = INDEX_DIR / "company_docs_chunks.json"
    manifest = DOCS_DIR / "manifest.json"
    if not store.exists() or not manifest.exists():
        return False
    indexed = {c["doc_id"] for c in json.loads(store.read_text(encoding="utf-8"))}
    expected = {m["doc_id"] for m in json.loads(manifest.read_text(encoding="utf-8"))}
    return indexed == expected


def ensure_index() -> RAGPipeline:
    pipeline = RAGPipeline(persist_dir=INDEX_DIR)
    if not index_is_current():
        banner("Building index (first run or corpus changed)")
        if not DOCS_DIR.is_dir():
            subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_dataset.py")], check=True)
        stats = pipeline.ingest(DOCS_DIR)
        print(json.dumps(stats, indent=2, default=str))
    return pipeline


def show_answer(engine: QAEngine, question: str, role: str, **kwargs) -> dict:
    result = engine.answer_question(question, user_role=role, **kwargs)
    print(f"\nQ: {question}")
    print(f"Role: {role}")
    print(f"A: {result['answer']}")
    print(f"Grounded: {result['grounded']}  |  Trace: {result['trace_id']}")
    for c in result["citations"]:
        print(f"  [{c['ref']}] {c['title']} ({c['chunk_id']})")
    if not result["citations"]:
        print("  (no citations)")
    return result


def scene_rbac(engine: QAEngine) -> None:
    banner("Scene 1 - Same question, different roles (RBAC)")
    question = "What was Q3 revenue?"
    show_answer(engine, question, "intern")
    print("\n-> Restricted finance doc was filtered out BEFORE the prompt; refusal leaks nothing.")
    show_answer(engine, question, "finance_manager")


def scene_trace(engine: QAEngine) -> None:
    banner("Scene 2 - Cited answer with a full trace")
    result = show_answer(engine, "What is the daily meal limit when travelling?", "employee")
    trace = engine.get_trace(result["trace_id"]) or {}
    print("\nFilters applied:", json.dumps(trace.get("access_filters_applied"), indent=2))
    print("\nRetrieved chunks (rank | chunk | semantic | keyword | rrf):")
    for c in trace.get("retrieved_chunks", []):
        print(
            f"  {c['rank']} | {c['chunk_id']} | {c['semantic_score']} | "
            f"{c['keyword_score']} | {c['rrf_score']}"
        )
    print("\nLatency (ms):", json.dumps(trace.get("latency_ms"), indent=2))
    print(f"\nFull trace: traces/{result['trace_id']}.json")


def scene_modes(engine: QAEngine) -> None:
    banner("Scene 3 - Hybrid vs keyword-only vs semantic-only")
    question = "How many days of PTO do new employees get?"
    for mode in ("keyword", "semantic", "hybrid"):
        result = engine.answer_question(question, user_role="employee", mode=mode)
        trace = engine.get_trace(result["trace_id"]) or {}
        top = [c["chunk_id"] for c in trace.get("retrieved_chunks", [])][:3]
        print(f"\n[{mode:8}] top chunks: {top}")
        print(f"           answer: {result['answer'][:140]}")


def scene_ci_gate() -> None:
    banner("Scene 4 - CI gate catches a bad chunking strategy")
    with tempfile.TemporaryDirectory() as tmp:
        for strategy in ("structural", "fixed"):
            print(f"\n$ python evals/run_evals.py --strategy {strategy} --strict")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "evals" / "run_evals.py"),
                    "--strategy",
                    strategy,
                    "--strict",
                    "--output",
                    str(Path(tmp) / f"{strategy}.json"),
                    "--summary",
                    str(Path(tmp) / f"{strategy}.md"),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            keep = ("CI GATE", "[ans_", "[leak_", "Answer Correctness", "Citation Accuracy", "Permission Leak")
            lines = [ln for ln in proc.stdout.splitlines() if any(k in ln for k in keep)]
            print("\n".join(ln[:200] for ln in lines[:8]))
            print(f"-> exit code {proc.returncode} ({'PASS' if proc.returncode == 0 else 'GATE FAILED'})")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the scripted RAG Q&A demo.")
    parser.add_argument("--auto", action="store_true", help="Do not pause between scenes.")
    parser.add_argument("--skip-eval", action="store_true", help="Skip the CI-gate scene.")
    args = parser.parse_args()

    banner("Production RAG Q&A over Company Documents - demo")
    engine = QAEngine(pipeline=ensure_index(), traces_dir=TRACES_DIR)

    scene_rbac(engine)
    pause(args.auto)
    scene_trace(engine)
    pause(args.auto)
    scene_modes(engine)
    if not args.skip_eval:
        pause(args.auto)
        scene_ci_gate()

    banner("Demo complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
