"""QAEngine behaviour: grounding, refusal, citations, tracing and LLM injection."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.run_evals import _check_faithfulness
from qa_engine import (
    REFUSAL_ANSWER,
    QAEngine,
    _extract_candidate_units,
    _extract_explicit_identifiers,
    build_prompt,
)
from rag_pipeline import RAGPipeline, RetrievedChunk


def make_chunk(excerpt: str, chunk_id: str = "d:0", doc_id: str = "d") -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        doc_id=doc_id,
        title="Doc",
        department="HR",
        sensitivity="internal",
        allowed_roles=["employee"],
        last_updated="2026-01-01",
        heading_path="Doc > Section",
        excerpt=excerpt,
        indexed_text="",
    )


@pytest.fixture()
def engine(corpus_pipeline: RAGPipeline, tmp_path: Path) -> QAEngine:
    return QAEngine(pipeline=corpus_pipeline, traces_dir=tmp_path)


class TestCandidateUnits:
    def test_markdown_table_rows_become_units_with_headers(self) -> None:
        chunk = make_chunk("| Item | Limit |\n| --- | --- |\n| Breakfast | $18 |\n| Dinner | $35 |")
        units = _extract_candidate_units(chunk)
        assert any("Breakfast" in u and "$18" in u for u in units)
        assert any("Dinner" in u and "$35" in u for u in units)

    def test_prose_is_split_into_sentences(self) -> None:
        units = _extract_candidate_units(make_chunk("Meals are capped at $75. Lodging is capped at $250."))
        assert any("$75" in u and "$250" not in u for u in units)

    @pytest.mark.parametrize("ident", ["SEV-1", "SEV-3"])
    def test_pdf_incident_rows_keep_identifier_with_values(self, ident: str) -> None:
        chunk = make_chunk(
            "Severity\nResponse Time\nOwner\nSEV-1\n15 minutes\nOn-call lead\nSEV-3\n8 hours\nService desk"
        )
        units = _extract_candidate_units(chunk)
        assert any(ident in u for u in units)

    def test_empty_excerpt_has_no_units(self) -> None:
        assert [u for u in _extract_candidate_units(make_chunk("")) if u.strip()] == []

    def test_single_line_pdf_rows_keep_column_header(self) -> None:
        chunk = make_chunk(
            "Level Role Title Base Salary Range Midpoint Target Bonus\n"
            "L4 Senior Engineer $148,000 - $182,000 $165,000 15%\n"
            "L5 Staff Engineer $185,000 - $225,000 $205,000 20%"
        )
        units = _extract_candidate_units(chunk)
        l4 = next(u for u in units if u.startswith("L4"))
        assert "$165,000" in l4 and "Midpoint" in l4
        assert "$205,000" not in l4


class TestIdentifiers:
    def test_extracts_quarters_levels_and_severities(self) -> None:
        found = _extract_explicit_identifiers("What was Q3 revenue for L4 during SEV-1?")
        assert {"q3", "l4", "sev-1"} <= {f.lower() for f in found}

    def test_plain_question_has_no_identifiers(self) -> None:
        assert not _extract_explicit_identifiers("what is the meal limit")


class TestPrompt:
    def test_prompt_numbers_chunks_and_includes_question(self) -> None:
        chunks = [make_chunk("alpha text", "d:0"), make_chunk("beta text", "d:1")]
        prompt = build_prompt("What is alpha?", chunks)
        assert "[1]" in prompt and "[2]" in prompt
        assert "alpha text" in prompt and "beta text" in prompt
        assert "What is alpha?" in prompt


class TestAnswering:
    def test_grounded_answer_has_citation_marker_and_metadata(self, engine: QAEngine) -> None:
        out = engine.answer_question("What is the daily meal limit when travelling?", user_role="employee")
        assert out["grounded"] is True
        assert "$75" in out["answer"]
        assert "[1]" in out["answer"]
        assert out["citations"][0]["doc_id"] == "hr_travel_policy"

    def test_every_marker_in_answer_has_a_matching_citation(self, engine: QAEngine) -> None:
        import re

        out = engine.answer_question("What is the daily meal limit when travelling?", user_role="employee")
        refs = {int(m) for m in re.findall(r"\[(\d+)\]", out["answer"])}
        assert refs == {c["ref"] for c in out["citations"]}

    def test_table_value_lookup_pdf(self, engine: QAEngine) -> None:
        out = engine.answer_question("What is the midpoint for L4 Senior Engineer?", user_role="hr")
        assert out["grounded"] is True
        assert "$165,000" in out["answer"]

    @pytest.mark.parametrize(
        "question",
        [
            "What is the CEO's favourite colour?",
            "How many moons does Jupiter have?",
            "What is the company's policy on teleportation allowances?",
        ],
    )
    def test_unanswerable_questions_are_refused(self, engine: QAEngine, question: str) -> None:
        out = engine.answer_question(question, user_role="exec")
        assert out["grounded"] is False
        assert out["answer"] == REFUSAL_ANSWER
        assert out["citations"] == []

    def test_unauthorised_role_gets_refusal_not_a_hint(self, engine: QAEngine) -> None:
        out = engine.answer_question("What was Q3 revenue?", user_role="intern")
        assert out["grounded"] is False
        assert "48.6" not in json.dumps(out)

    def test_unknown_role_is_refused(self, engine: QAEngine) -> None:
        out = engine.answer_question("What is the daily meal limit?", user_role="stranger")
        assert out["grounded"] is False and out["citations"] == []

    def test_response_contract_keys(self, engine: QAEngine) -> None:
        out = engine.answer_question("What is the daily meal limit?", user_role="employee")
        assert set(out) == {"question", "user_role", "answer", "citations", "grounded", "trace_id"}

    def test_answers_are_deterministic_without_llm(self, engine: QAEngine) -> None:
        q = "What is the daily meal limit when travelling?"
        a = engine.answer_question(q, user_role="employee")
        b = engine.answer_question(q, user_role="employee")
        assert a["answer"] == b["answer"]
        assert [c["chunk_id"] for c in a["citations"]] == [c["chunk_id"] for c in b["citations"]]


class TestTracing:
    def test_trace_written_to_disk_and_jsonl(self, engine: QAEngine, tmp_path: Path) -> None:
        out = engine.answer_question("What is the daily meal limit?", user_role="employee")
        assert (tmp_path / f"{out['trace_id']}.json").is_file()
        lines = (tmp_path / "traces.jsonl").read_text(encoding="utf-8").strip().splitlines()
        assert out["trace_id"] in {json.loads(line)["trace_id"] for line in lines}

    def test_trace_is_recoverable_from_disk_by_new_engine(
        self, corpus_pipeline: RAGPipeline, engine: QAEngine, tmp_path: Path
    ) -> None:
        out = engine.answer_question("What is the daily meal limit?", user_role="employee")
        fresh = QAEngine(pipeline=corpus_pipeline, traces_dir=tmp_path)
        trace = fresh.get_trace(out["trace_id"])
        assert trace is not None and trace["question"] == out["question"]

    def test_unknown_trace_returns_none(self, engine: QAEngine) -> None:
        assert engine.get_trace("tr_000000") is None

    def test_trace_contains_required_sections(self, engine: QAEngine) -> None:
        out = engine.answer_question("What is the daily meal limit?", user_role="employee")
        trace = engine.get_trace(out["trace_id"])
        assert trace is not None
        for key in (
            "access_filters_applied",
            "retrieved_chunks",
            "prompt_sent_to_model",
            "final_answer",
            "latency_ms",
            "timestamp",
        ):
            assert key in trace
        for stage in ("prompt_build_ms", "generation_ms", "total_ms"):
            assert stage in trace["latency_ms"]

    def test_trace_for_intern_never_contains_restricted_text(self, engine: QAEngine) -> None:
        out = engine.answer_question("What was Q3 revenue?", user_role="intern")
        trace = engine.get_trace(out["trace_id"])
        assert trace is not None
        assert "48.6" not in json.dumps(trace)

    def test_trace_ids_are_unique(self, engine: QAEngine) -> None:
        ids = {engine.answer_question("meal limit", user_role="employee")["trace_id"] for _ in range(5)}
        assert len(ids) == 5

    def test_engine_without_traces_dir_keeps_traces_in_memory(self, corpus_pipeline: RAGPipeline) -> None:
        engine = QAEngine(pipeline=corpus_pipeline, traces_dir=None)
        out = engine.answer_question("meal limit", user_role="employee")
        assert engine.get_trace(out["trace_id"]) is not None


class TestInjectedLlm:
    def test_llm_answer_with_valid_markers_is_grounded(self, corpus_pipeline: RAGPipeline, tmp_path: Path) -> None:
        engine = QAEngine(
            pipeline=corpus_pipeline, traces_dir=tmp_path, llm_fn=lambda _p: "Up to $75 per day for meals [1]."
        )
        out = engine.answer_question("What is the daily meal limit when travelling?", user_role="employee")
        assert out["grounded"] is True
        assert [c["ref"] for c in out["citations"]] == [1]
        assert _check_faithfulness(out)[0] is True

    def test_llm_answer_without_markers_is_refused(self, corpus_pipeline: RAGPipeline, tmp_path: Path) -> None:
        engine = QAEngine(pipeline=corpus_pipeline, traces_dir=tmp_path, llm_fn=lambda _p: "It is $75.")
        out = engine.answer_question("What is the daily meal limit when travelling?", user_role="employee")
        assert out["grounded"] is False and out["answer"] == REFUSAL_ANSWER

    def test_llm_hallucinated_marker_out_of_range_is_ignored(self, corpus_pipeline: RAGPipeline, tmp_path: Path) -> None:
        engine = QAEngine(pipeline=corpus_pipeline, traces_dir=tmp_path, llm_fn=lambda _p: "Made up [99].")
        out = engine.answer_question("What is the daily meal limit when travelling?", user_role="employee")
        assert out["grounded"] is False

    def test_llm_admitting_ignorance_is_refused(self, corpus_pipeline: RAGPipeline, tmp_path: Path) -> None:
        engine = QAEngine(
            pipeline=corpus_pipeline,
            traces_dir=tmp_path,
            llm_fn=lambda _p: "I don't have enough information to answer.",
        )
        out = engine.answer_question("What is the daily meal limit when travelling?", user_role="employee")
        assert out["grounded"] is False

    def test_llm_is_not_called_when_nothing_is_authorised(self, corpus_pipeline: RAGPipeline, tmp_path: Path) -> None:
        calls: list[str] = []
        engine = QAEngine(pipeline=corpus_pipeline, traces_dir=tmp_path, llm_fn=lambda p: calls.append(p) or "x [1]")
        out = engine.answer_question("What was Q3 revenue?", user_role="stranger")
        assert out["grounded"] is False
        assert calls == []

    def test_prompt_contains_only_authorised_documents(self, corpus_pipeline: RAGPipeline, tmp_path: Path) -> None:
        prompts: list[str] = []

        def llm(prompt: str) -> str:
            prompts.append(prompt)
            return "ok [1]"

        QAEngine(pipeline=corpus_pipeline, traces_dir=tmp_path, llm_fn=llm).answer_question(
            "What was Q3 revenue?", user_role="intern"
        )
        assert all("fin_q3_revenue_report" not in p and "48.6" not in p for p in prompts)
