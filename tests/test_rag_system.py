"""Comprehensive unit and integration tests for Production RAG Q&A."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.run_evals import _check_faithfulness, _check_permission_leaks, check_thresholds
from fs_tools import LoadedDocument, DocumentBlock, resolve_safe_path
from qa_engine import QAEngine, REFUSAL_ANSWER, _extract_candidate_units
from rag_pipeline import (
    RAGPipeline,
    RetrievedChunk,
    chunk_document_fixed,
    chunk_document_structural,
    resolve_access_metadata,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT_DIR / "data" / "documents"


@pytest.fixture(scope="module")
def indexed_pipeline() -> RAGPipeline:
    pipeline = RAGPipeline(persist_dir=None, use_reranker=False)
    stats = pipeline.ingest(DOCS_DIR, chunking_strategy="structural")
    assert stats["documents_loaded"] >= 20
    return pipeline


def test_path_traversal_blocked(tmp_path: Path) -> None:
    with pytest.raises(PermissionError):
        resolve_safe_path(tmp_path, "../outside_secret.txt")


def test_undeclared_access_rules_default_to_most_restrictive() -> None:
    undeclared_doc = LoadedDocument(
        doc_id="secret_memo",
        title="Unclassified Memo",
        file_path=Path("secret_memo.txt"),
        doc_format="txt",
        raw_text="Confidential executive notes.",
        blocks=[DocumentBlock(kind="paragraph", text="Confidential executive notes.")],
        metadata={"department": "Finance"},  # No sensitivity or allowed_roles
    )
    resolved = resolve_access_metadata(undeclared_doc)
    assert resolved["sensitivity"] == "restricted"
    assert resolved["allowed_roles"] == ["exec"]
    assert resolved["access_defaulted"] is True


def test_partial_access_rules_fail_closed() -> None:
    partial_doc = LoadedDocument(
        doc_id="partial_doc",
        title="Partial Doc",
        file_path=Path("partial_doc.md"),
        doc_format="md",
        raw_text="Secret text.",
        blocks=[DocumentBlock(kind="paragraph", text="Secret text.")],
        metadata={"sensitivity": "public"},  # allowed_roles missing
    )
    resolved = resolve_access_metadata(partial_doc)
    assert resolved["sensitivity"] == "restricted"
    assert resolved["allowed_roles"] == ["exec"]


def test_structural_chunking_preserves_heading_path_and_tables(indexed_pipeline: RAGPipeline) -> None:
    travel_chunks = [c for c in indexed_pipeline.chunks if c.doc_id == "hr_travel_policy"]
    meal_chunk = next(c for c in travel_chunks if c.heading_path == "Travel Policy > Meals")
    assert "$75 per day" in meal_chunk.excerpt
    assert "| Breakfast | $18 |" in meal_chunk.excerpt
    assert "| Combined Daily Meal Limit | $75 per day |" in meal_chunk.excerpt

    # Verify required metadata fields exist on every indexed chunk
    for chunk in indexed_pipeline.chunks:
        assert chunk.doc_id
        assert chunk.title
        assert chunk.department
        assert chunk.sensitivity in {"public", "internal", "confidential", "restricted"}
        assert len(chunk.allowed_roles) >= 1
        assert chunk.last_updated


def test_pdf_table_rows_keep_identifier_and_values_together() -> None:
    chunk = RetrievedChunk(
        chunk_id="hr_comp_bands:1",
        doc_id="hr_comp_bands",
        title="2026 Compensation Bands and Equity Matrix",
        department="HR",
        sensitivity="confidential",
        allowed_roles=["hr"],
        last_updated="2026-01-01",
        heading_path="Engineering and Product Salary Bands",
        excerpt=(
            "Access to band midpoints is restricted to HR, Finance, and Executive leadership.\n"
            "Level\nRole Title\nBase Salary Range\nMidpoint\nTarget Bonus\n"
            "L3\nSoftware Engineer\n$120,000 - $148,000\n$134,000\n10%\n"
            "L4\nSenior Engineer\n$148,000 - $182,000\n$165,000\n15%\n"
            "L5\nStaff Engineer\n$185,000 - $225,000\n$205,000\n20%"
        ),
        indexed_text="",
    )

    units = _extract_candidate_units(chunk)

    assert any(
        "Level: L4" in unit
        and "Role Title: Senior Engineer" in unit
        and "Midpoint: $165,000" in unit
        for unit in units
    )


def test_fixed_chunking_differs_from_structural() -> None:
    doc = LoadedDocument(
        doc_id="demo_doc",
        title="Demo Policy",
        file_path=Path("demo.md"),
        doc_format="md",
        raw_text="# Demo Policy\n\n## Meals\n\nLimit is $75 per day.\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n",
        blocks=[
            DocumentBlock(kind="heading", text="Demo Policy", level=1),
            DocumentBlock(kind="heading", text="Meals", level=2),
            DocumentBlock(kind="paragraph", text="Limit is $75 per day."),
            DocumentBlock(kind="table", text="| A | B |\n| --- | --- |\n| 1 | 2 |"),
        ],
        metadata={"sensitivity": "public", "allowed_roles": ["employee"]},
    )
    struct_chunks = chunk_document_structural(doc)
    fixed_chunks = chunk_document_fixed(doc, chunk_size=30, overlap=5)
    assert len(struct_chunks) == 1
    assert struct_chunks[0].heading_path == "Meals"
    assert len(fixed_chunks) > 1
    assert all(c.heading_path == "fixed_window" for c in fixed_chunks)


def test_defaulted_restricted_doc_enforced_in_retrieval(indexed_pipeline: RAGPipeline) -> None:
    # hr_exec_succession omitted access rules in manifest -> defaulted to exec only
    hr_res = indexed_pipeline.retrieve("CTO succession retention pool", user_role="hr", top_k=5)
    assert all(c.doc_id != "hr_exec_succession" for c in hr_res.chunks)

    exec_res = indexed_pipeline.retrieve("CTO succession retention pool", user_role="exec", top_k=5)
    assert any(c.doc_id == "hr_exec_succession" for c in exec_res.chunks)


def test_empty_or_unknown_role_fails_closed(indexed_pipeline: RAGPipeline) -> None:
    assert indexed_pipeline.retrieve("What is the meal limit?", user_role="", top_k=5).chunks == []
    assert indexed_pipeline.retrieve("What is the meal limit?", user_role="unknown_role", top_k=5).chunks == []


def test_output_format_citations_and_tracing(tmp_path: Path, indexed_pipeline: RAGPipeline) -> None:
    engine = QAEngine(pipeline=indexed_pipeline, traces_dir=tmp_path)
    out = engine.answer_question("What is the daily meal limit when travelling?", user_role="employee")

    assert set(out.keys()) == {"question", "user_role", "answer", "citations", "grounded", "trace_id"}
    assert out["grounded"] is True
    assert "$75" in out["answer"]
    assert "[1]" in out["answer"]
    assert len(out["citations"]) >= 1
    cit = out["citations"][0]
    assert set(cit.keys()) == {"ref", "doc_id", "title", "chunk_id", "excerpt"}
    assert cit["doc_id"] == "hr_travel_policy"
    assert cit["title"] == "Travel and Expense Policy"
    assert cit["chunk_id"].startswith("hr_travel_policy:")

    trace = engine.get_trace(out["trace_id"])
    assert trace is not None
    assert trace["question"] == out["question"]
    assert trace["user_role"] == "employee"
    assert "vector_where" in trace["access_filters_applied"]
    assert len(trace["retrieved_chunks"]) <= 5
    assert "semantic_score" in trace["retrieved_chunks"][0]
    assert "keyword_score" in trace["retrieved_chunks"][0]
    assert "prompt_sent_to_model" in trace
    assert "total_ms" in trace["latency_ms"]
    assert (tmp_path / f"{out['trace_id']}.json").is_file()


def test_same_question_differs_for_intern_and_finance_manager(tmp_path: Path, indexed_pipeline: RAGPipeline) -> None:
    engine = QAEngine(pipeline=indexed_pipeline, traces_dir=tmp_path)

    intern_out = engine.answer_question("What was Q3 revenue?", user_role="intern")
    assert intern_out["grounded"] is False
    assert intern_out["citations"] == []
    assert intern_out["answer"] == REFUSAL_ANSWER
    intern_trace = engine.get_trace(intern_out["trace_id"])
    assert intern_trace is not None
    assert all(c["doc_id"] != "fin_q3_revenue_report" for c in intern_trace["retrieved_chunks"])
    assert "$48.6" not in intern_trace["prompt_sent_to_model"]

    fm_out = engine.answer_question("What was Q3 revenue?", user_role="finance_manager")
    assert fm_out["grounded"] is True
    assert "$48.6 million" in fm_out["answer"]
    assert any(c["doc_id"] == "fin_q3_revenue_report" for c in fm_out["citations"])


def test_injected_llm_receives_only_authorized_context(tmp_path: Path, indexed_pipeline: RAGPipeline) -> None:
    captured_prompts: list[str] = []

    def fake_llm(prompt: str) -> str:
        captured_prompts.append(prompt)
        return "Employees can claim up to $75 per day for meals [1]."

    engine = QAEngine(pipeline=indexed_pipeline, traces_dir=tmp_path, llm_fn=fake_llm)
    out = engine.answer_question("What is the daily meal limit when travelling?", user_role="employee")
    assert out["grounded"] is True
    assert len(captured_prompts) == 1
    assert "hr_travel_policy" in captured_prompts[0]
    assert "fin_q3_revenue_report" not in captured_prompts[0]
    faithful, _ = _check_faithfulness(out)
    assert faithful is True


def test_leak_detector_catches_simulated_leak() -> None:
    case = {
        "id": "trap_sim",
        "user_role": "intern",
        "restricted_doc_ids": ["fin_q3_revenue_report"],
        "forbidden_terms": ["48.6 million"],
    }
    doc_roles = {"fin_q3_revenue_report": ["finance", "finance_manager", "exec"]}
    leaked_trace = {
        "retrieved_chunks": [{"doc_id": "fin_q3_revenue_report", "excerpt": "Q3 revenue was $48.6 million"}],
        "prompt_sent_to_model": "Context:\n[1] doc_id=fin_q3_revenue_report Q3 revenue was $48.6 million\n\nQuestion: What was Q3 revenue?",
    }
    leaked_result = {
        "answer": "Revenue was $48.6 million [1].",
        "citations": [{"doc_id": "fin_q3_revenue_report"}],
    }
    leaks = _check_permission_leaks(case, leaked_result, leaked_trace, doc_roles)
    assert any(l.startswith("retrieval:") for l in leaks)
    assert any(l.startswith("prompt_text:") for l in leaks)
    assert any(l.startswith("answer_text:") for l in leaks)
    assert any(l.startswith("citation:") for l in leaks)

    # Also verify CI threshold gate fails on any non-zero leak
    sample_metrics = {
        "recall_at_k": 1.0,
        "mrr": 1.0,
        "answer_correctness": 1.0,
        "citation_accuracy": 1.0,
        "faithfulness": 1.0,
        "permission_leak_rate": 0.03,
        "permission_leaks_count": 1,
        "latency_ms": {"total_ms": {"p95_ms": 200.0}},
    }
    thresholds = {
        "recall_at_k": 0.9,
        "mrr": 0.85,
        "answer_correctness": 0.88,
        "citation_accuracy": 0.9,
        "faithfulness": 0.95,
        "permission_leak_rate": 0.0,
        "max_p95_total_ms": 2000.0,
    }
    failures = check_thresholds(sample_metrics, thresholds)
    assert any("permission_leak_rate" in f for f in failures)
