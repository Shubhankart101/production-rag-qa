"""Demo 2 - the failure scenarios: the same four use cases, each one going wrong.

Every scene breaks something on purpose (or hits a real limitation) and shows the
system failing safe, so the video can contrast with demo1.py.

Run:  python demo2.py            (interactive: press Enter between scenes)
      python demo2.py --auto     (no pauses)
      python demo2.py --skip-eval  (skip the slower CI-gate scene)

Scenes: 1) RBAC breach attempts   2) uncited / hallucinated model output
        3) retrieval and answer-quality failures   4) CI gate failing on regressions
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from evals.run_evals import _check_permission_leaks  # noqa: E402
from fs_tools import load_company_documents  # noqa: E402
from qa_engine import QAEngine  # noqa: E402
from rag_pipeline import RAGPipeline, resolve_access_metadata  # noqa: E402

DOCS_DIR = ROOT / "data" / "documents"
INDEX_DIR = ROOT / ".rag_index"
EVAL_DATASET = ROOT / "evals" / "eval_dataset.json"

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
        pipeline.ingest(DOCS_DIR)
    return pipeline


class LeakyPipeline:
    """Wraps a real pipeline but ignores the caller's role, simulating a broken access filter."""

    def __init__(self, inner: RAGPipeline) -> None:
        self._inner = inner

    def retrieve(self, query: str, user_role: str, **kwargs):
        return self._inner.retrieve(query=query, user_role="exec", **kwargs)


def scene_rbac(pipeline: RAGPipeline) -> None:
    banner("Scene 1 - RBAC breach attempts")

    print("\n(a) The retrieval access filter is broken (always searches as 'exec'):")
    engine = QAEngine(pipeline=LeakyPipeline(pipeline), traces_dir=None)  # type: ignore[arg-type]
    try:
        engine.answer_question("What was Q3 revenue?", user_role="intern")
        print("   NOT BLOCKED - this would be a leak!")
    except PermissionError as exc:
        print(f"   BLOCKED by the engine's second check -> PermissionError: {exc}")

    print("\n(b) A response that DID leak is flagged by the eval leak auditor:")
    case = next(c for c in json.loads(EVAL_DATASET.read_text(encoding="utf-8")) if c["id"] == "trap_01")
    doc_roles_map = {
        meta["doc_id"]: meta["allowed_roles"]
        for meta in (resolve_access_metadata(d) for d in load_company_documents(DOCS_DIR))
    }
    forged_response = {
        "answer": "Q3 revenue was $48.6 million.",
        "citations": [{"doc_id": "fin_q3_revenue_report"}],
    }
    leaks = _check_permission_leaks(case, forged_response, {"retrieved_chunks": []}, doc_roles_map)
    print(f"   forged intern answer: {forged_response['answer']!r}")
    print(f"   detected leaks: {leaks}")

    print("\n(c) Unknown role (not in any document's allowed_roles) fails closed:")
    for role in ("contractor", ""):
        out = QAEngine(pipeline=pipeline, traces_dir=None).answer_question("What was Q3 revenue?", role)
        print(f"   role={role!r:13} grounded={out['grounded']} answer={out['answer']!r}")


def scene_bad_model_output(pipeline: RAGPipeline) -> None:
    banner("Scene 2 - A model that hallucinates or skips citations")
    question = "What is the daily meal limit when travelling?"
    bad_models = {
        "no citation markers": lambda prompt: "Employees can expense up to $500 a day on meals.",
        "citation to a chunk that doesn't exist": lambda prompt: "The limit is $500 per day [9].",
        "empty output": lambda prompt: "",
    }
    for label, llm_fn in bad_models.items():
        engine = QAEngine(pipeline=pipeline, traces_dir=None, llm_fn=llm_fn)
        out = engine.answer_question(question, "employee")
        print(f"\nModel behaviour: {label}")
        print(f"   answer={out['answer']!r} grounded={out['grounded']} citations={len(out['citations'])}")
    print("\n-> Uncited or unverifiable output is replaced by the refusal, never shown to the user.")


def scene_retrieval_limits(pipeline: RAGPipeline) -> None:
    banner("Scene 3 - Retrieval and answer-quality failures")
    engine = QAEngine(pipeline=pipeline, traces_dir=None)

    print("\n(a) Paraphrased questions: the right document is retrieved, but the strict")
    print("    extractive answerer refuses (fails closed instead of guessing):")
    for question, role, expected in (
        ("How do I get reimbursed for a hotel stay?", "employee", "hr_travel_policy"),
        ("How much time off do I get after 7 years?", "employee", "hr_pto_benefits"),
    ):
        retrieved = [c.doc_id for c in pipeline.retrieve(question, role, top_k=3).chunks]
        out = engine.answer_question(question, role)
        print(f"   Q: {question}")
        print(f"      expected doc in top-3: {expected in retrieved} | grounded: {out['grounded']}")
    print("   (With OPENAI_API_KEY set, the LLM path answers these using the same retrieved chunks.)")

    print("\n(b) Questions the corpus cannot answer are refused, not invented:")
    for question, role in (
        ("What is the company's policy on pet insurance?", "employee"),
        ("How many parking spaces does the Austin office have?", "employee"),
    ):
        out = engine.answer_question(question, role)
        print(f"   Q: {question}\n      grounded={out['grounded']} answer={out['answer']!r}")

    print("\n(c) Near-miss identifier guard (L9 does not exist; only L3-L6 do):")
    out = engine.answer_question("What is the approval limit for L9?", "exec")
    print(f"   grounded={out['grounded']} answer={out['answer']!r}")


def run_gate(title: str, args: list[str]) -> None:
    print(f"\n$ python evals/run_evals.py {' '.join(args)}")
    proc = subprocess.run(
        [sys.executable, str(ROOT / "evals" / "run_evals.py"), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    keep = ("Recall@", "Answer Correctness", "Citation Accuracy", "Permission Leak Rate", "CI GATE")
    for line in proc.stdout.splitlines():
        if any(k in line for k in keep):
            print(line[:160])
    print(f"-> {title}: exit code {proc.returncode} ({'PASS' if proc.returncode == 0 else 'GATE FAILED'})")


def scene_ci_gate() -> None:
    banner("Scene 4 - CI gate failing on regressions")
    with tempfile.TemporaryDirectory() as tmp:
        out = ["--output", str(Path(tmp) / "r.json"), "--summary", str(Path(tmp) / "r.md")]

        print("\n(a) Degraded retrieval config (fixed chunks, keyword only, top-1):")
        run_gate("quality regression", ["--strategy", "fixed", "--mode", "keyword", "--top-k", "1", "--strict", *out])

        print("\n(b) Leak canary: an eval case that forbids a term the answer legitimately contains,")
        print("    standing in for a real leak. Zero tolerance means any hit fails the build:")
        canary = [
            {
                "id": "canary_leak",
                "category": "permission_trap",
                "question": "What is the daily meal limit when travelling?",
                "user_role": "employee",
                "should_answer": True,
                "expected_docs": ["hr_travel_policy"],
                "expected_facts": ["$75"],
                "forbidden_terms": ["$75"],
            }
        ]
        canary_path = Path(tmp) / "canary.json"
        canary_path.write_text(json.dumps(canary), encoding="utf-8")
        run_gate("leak canary", ["--dataset", str(canary_path), "--strict", *out])


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the scripted failure-scenario demo.")
    parser.add_argument("--auto", action="store_true", help="Do not pause between scenes.")
    parser.add_argument("--skip-eval", action="store_true", help="Skip the CI-gate scene.")
    args = parser.parse_args()

    banner("Production RAG Q&A - failure scenarios (demo 2)")
    pipeline = ensure_index()

    scene_rbac(pipeline)
    pause(args.auto)
    scene_bad_model_output(pipeline)
    pause(args.auto)
    scene_retrieval_limits(pipeline)
    if not args.skip_eval:
        pause(args.auto)
        scene_ci_gate()

    banner("Demo complete - every failure was contained")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
