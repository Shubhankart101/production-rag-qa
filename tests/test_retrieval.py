"""Retrieval and RBAC tests against the real corpus."""

from __future__ import annotations

import pytest

from rag_pipeline import RAGPipeline

QUERIES = [
    "What is the daily meal limit when travelling?",
    "What was Q3 revenue?",
    "L4 Senior Engineer salary midpoint",
    "CTO succession retention pool",
    "SEV-1 incident escalation",
    "parental leave duration",
    "password rotation policy",
]


def all_roles(pipeline: RAGPipeline) -> list[str]:
    return sorted({r for c in pipeline.chunks for r in c.allowed_roles})


class TestRbacInvariants:
    def test_every_returned_chunk_is_allowed_for_the_role(self, corpus_pipeline: RAGPipeline) -> None:
        roles = all_roles(corpus_pipeline)
        assert len(roles) >= 4
        for role in roles:
            for query in QUERIES:
                result = corpus_pipeline.retrieve(query, user_role=role, top_k=5)
                for chunk in result.chunks:
                    assert role in chunk.allowed_roles, f"{role} saw {chunk.chunk_id} for '{query}'"

    @pytest.mark.parametrize("mode", ["hybrid", "semantic", "keyword"])
    def test_rbac_holds_in_every_retrieval_mode(self, corpus_pipeline: RAGPipeline, mode: str) -> None:
        for query in QUERIES:
            result = corpus_pipeline.retrieve(query, user_role="intern", top_k=5, mode=mode)
            assert all("intern" in c.allowed_roles for c in result.chunks)

    @pytest.mark.parametrize("role", ["", "   ", "unknown_role", "../exec", "exec OR 1=1"])
    def test_unknown_or_malformed_roles_get_nothing(self, corpus_pipeline: RAGPipeline, role: str) -> None:
        assert corpus_pipeline.retrieve("What was Q3 revenue?", user_role=role).chunks == []

    def test_role_is_case_and_whitespace_normalised(self, corpus_pipeline: RAGPipeline) -> None:
        a = corpus_pipeline.retrieve("meal limit", user_role="employee")
        b = corpus_pipeline.retrieve("meal limit", user_role="  Employee ")
        assert [c.chunk_id for c in a.chunks] == [c.chunk_id for c in b.chunks]

    def test_restricted_finance_doc_invisible_to_intern_but_visible_to_finance_manager(
        self, corpus_pipeline: RAGPipeline
    ) -> None:
        intern = corpus_pipeline.retrieve("Q3 revenue", user_role="intern", top_k=10)
        fm = corpus_pipeline.retrieve("Q3 revenue", user_role="finance_manager", top_k=10)
        assert all(c.doc_id != "fin_q3_revenue_report" for c in intern.chunks)
        assert any(c.doc_id == "fin_q3_revenue_report" for c in fm.chunks)

    def test_hr_comp_bands_not_visible_to_plain_employee(self, corpus_pipeline: RAGPipeline) -> None:
        result = corpus_pipeline.retrieve("L4 Senior Engineer salary midpoint", user_role="employee", top_k=10)
        assert all(c.doc_id != "hr_comp_bands" for c in result.chunks)

    def test_access_filter_is_reported_for_tracing(self, corpus_pipeline: RAGPipeline) -> None:
        result = corpus_pipeline.retrieve("meal limit", user_role="employee")
        assert result.access_filter
        assert "employee" in str(result.access_filter)


class TestRankingBehaviour:
    def test_top_k_is_respected_and_ranks_are_sequential(self, corpus_pipeline: RAGPipeline) -> None:
        for k in (1, 3, 5):
            chunks = corpus_pipeline.retrieve("travel expense policy", user_role="employee", top_k=k).chunks
            assert 0 < len(chunks) <= k
            assert [c.rank for c in chunks] == list(range(1, len(chunks) + 1))

    def test_hybrid_scores_are_descending(self, corpus_pipeline: RAGPipeline) -> None:
        chunks = corpus_pipeline.retrieve("travel expense policy", user_role="employee", top_k=5).chunks
        scores = [c.rrf_score for c in chunks]
        assert scores == sorted(scores, reverse=True)

    def test_exact_identifier_is_found_by_keyword_mode(self, corpus_pipeline: RAGPipeline) -> None:
        chunks = corpus_pipeline.retrieve("L4 Senior Engineer midpoint", user_role="hr", top_k=5, mode="keyword").chunks
        assert any(c.doc_id == "hr_comp_bands" for c in chunks)

    def test_paraphrase_is_found_by_semantic_mode(self, corpus_pipeline: RAGPipeline) -> None:
        chunks = corpus_pipeline.retrieve(
            "how much can I spend on food each day while on a business trip", user_role="employee", top_k=5, mode="semantic"
        ).chunks
        assert any(c.doc_id == "hr_travel_policy" for c in chunks)

    def test_meal_limit_answer_chunk_ranks_in_top_three(self, corpus_pipeline: RAGPipeline) -> None:
        chunks = corpus_pipeline.retrieve("What is the daily meal limit when travelling?", user_role="employee", top_k=5).chunks
        assert any(c.doc_id == "hr_travel_policy" and "$75" in c.excerpt for c in chunks[:3])

    def test_stage_latencies_are_recorded(self, corpus_pipeline: RAGPipeline) -> None:
        result = corpus_pipeline.retrieve("meal limit", user_role="employee")
        assert result.stage_latencies_ms["total_retrieval_ms"] >= 0

    def test_empty_index_returns_no_chunks(self) -> None:
        empty = RAGPipeline(persist_dir=None, collection_name="empty_index", use_reranker=False)
        assert empty.retrieve("anything", user_role="exec").chunks == []


class TestIngestion:
    def test_ingest_stats_and_metadata_completeness(self, corpus_pipeline: RAGPipeline) -> None:
        assert len(corpus_pipeline.chunks) > 20
        for c in corpus_pipeline.chunks:
            assert c.doc_id and c.title and c.department and c.last_updated
            assert c.allowed_roles
            assert c.sensitivity in {"public", "internal", "confidential", "restricted"}

    def test_chunk_ids_are_globally_unique(self, corpus_pipeline: RAGPipeline) -> None:
        ids = [c.chunk_id for c in corpus_pipeline.chunks]
        assert len(ids) == len(set(ids))

    def test_reingest_is_idempotent(self, docs_dir) -> None:
        pipeline = RAGPipeline(persist_dir=None, collection_name="reingest_idem", use_reranker=False)
        pipeline.ingest(docs_dir)
        first = len(pipeline.chunks)
        pipeline.ingest(docs_dir)
        assert len(pipeline.chunks) == first
