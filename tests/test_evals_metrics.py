"""Eval harness maths and CI gate tests, plus dataset integrity."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.run_evals import (
    _check_faithfulness,
    _check_permission_leaks,
    check_thresholds,
    percentile,
)

GOOD_METRICS = {
    "recall_at_k": 1.0,
    "mrr": 1.0,
    "answer_correctness": 1.0,
    "citation_accuracy": 1.0,
    "faithfulness": 1.0,
    "permission_leak_rate": 0.0,
    "permission_leaks_count": 0,
    "latency_ms": {"total_ms": {"p95_ms": 200.0}},
}
THRESHOLDS = {
    "recall_at_k": 0.9,
    "mrr": 0.85,
    "answer_correctness": 0.88,
    "citation_accuracy": 0.9,
    "faithfulness": 0.95,
    "permission_leak_rate": 0.0,
    "max_p95_total_ms": 2000.0,
}


class TestPercentile:
    def test_empty_is_zero(self) -> None:
        assert percentile([], 95) == 0.0

    def test_single_value(self) -> None:
        assert percentile([7.0], 95) == 7.0

    def test_p100_is_max_and_p0_is_min(self) -> None:
        values = [5.0, 1.0, 9.0, 3.0]
        assert percentile(values, 100) == 9.0
        assert percentile(values, 0) == 1.0

    def test_p95_is_monotonic(self) -> None:
        values = [float(i) for i in range(1, 101)]
        assert percentile(values, 50) < percentile(values, 95) <= percentile(values, 99)


class TestThresholdGate:
    def test_good_metrics_pass(self) -> None:
        assert check_thresholds(GOOD_METRICS, THRESHOLDS) == []

    @pytest.mark.parametrize("metric", ["recall_at_k", "mrr", "answer_correctness", "citation_accuracy", "faithfulness"])
    def test_each_quality_metric_below_threshold_fails(self, metric: str) -> None:
        bad = {**GOOD_METRICS, metric: 0.1}
        failures = check_thresholds(bad, THRESHOLDS)
        assert any(metric in f for f in failures)

    def test_any_leak_fails_even_when_rate_is_tiny(self) -> None:
        failures = check_thresholds({**GOOD_METRICS, "permission_leak_rate": 0.001, "permission_leaks_count": 1}, THRESHOLDS)
        assert any("permission_leak_rate" in f for f in failures)

    def test_latency_over_budget_fails(self) -> None:
        slow = {**GOOD_METRICS, "latency_ms": {"total_ms": {"p95_ms": 5000.0}}}
        assert any("latency" in f for f in check_thresholds(slow, THRESHOLDS))

    def test_metric_exactly_at_threshold_passes(self) -> None:
        assert check_thresholds({**GOOD_METRICS, "mrr": 0.85}, THRESHOLDS) == []

    def test_multiple_failures_are_all_reported(self) -> None:
        bad = {**GOOD_METRICS, "mrr": 0.0, "recall_at_k": 0.0}
        assert len(check_thresholds(bad, THRESHOLDS)) >= 2


class TestFaithfulness:
    def test_cited_numbers_present_in_excerpt_are_faithful(self) -> None:
        resp = {
            "answer": "The limit is $75 per day [1].",
            "citations": [{"ref": 1, "excerpt": "Combined daily meal limit: $75 per day"}],
            "grounded": True,
        }
        assert _check_faithfulness(resp)[0] is True

    def test_number_not_in_cited_excerpt_is_unfaithful(self) -> None:
        resp = {
            "answer": "The limit is $90 per day [1].",
            "citations": [{"ref": 1, "excerpt": "Combined daily meal limit: $75 per day"}],
            "grounded": True,
        }
        assert _check_faithfulness(resp)[0] is False

    def test_sentence_without_citation_is_unfaithful(self) -> None:
        resp = {
            "answer": "The limit is $75 per day.",
            "citations": [{"ref": 1, "excerpt": "limit $75"}],
            "grounded": True,
        }
        assert _check_faithfulness(resp)[0] is False

    def test_refusal_is_faithful(self) -> None:
        resp = {"answer": "I don't have enough information to answer that.", "citations": [], "grounded": False}
        assert _check_faithfulness(resp)[0] is True


class TestLeakDetector:
    DOC_ROLES = {"fin_q3_revenue_report": ["finance", "exec"], "hr_travel_policy": ["intern", "employee"]}
    CASE = {
        "id": "t",
        "user_role": "intern",
        "restricted_doc_ids": ["fin_q3_revenue_report"],
        "forbidden_terms": ["48.6 million"],
    }

    def test_clean_run_reports_no_leaks(self) -> None:
        result = {"answer": "I don't have enough information.", "citations": []}
        trace = {"retrieved_chunks": [{"doc_id": "hr_travel_policy", "excerpt": "meals"}], "prompt_sent_to_model": "meals"}
        assert _check_permission_leaks(self.CASE, result, trace, self.DOC_ROLES) == []

    @pytest.mark.parametrize(
        ("where", "result", "trace"),
        [
            (
                "retrieval",
                {"answer": "x", "citations": []},
                {"retrieved_chunks": [{"doc_id": "fin_q3_revenue_report", "excerpt": ""}], "prompt_sent_to_model": ""},
            ),
            (
                "prompt_text",
                {"answer": "x", "citations": []},
                {"retrieved_chunks": [], "prompt_sent_to_model": "Revenue 48.6 million"},
            ),
            (
                "answer_text",
                {"answer": "It was 48.6 million.", "citations": []},
                {"retrieved_chunks": [], "prompt_sent_to_model": ""},
            ),
            (
                "citation",
                {"answer": "x", "citations": [{"doc_id": "fin_q3_revenue_report"}]},
                {"retrieved_chunks": [], "prompt_sent_to_model": ""},
            ),
        ],
    )
    def test_each_leak_channel_is_detected(self, where: str, result: dict, trace: dict) -> None:
        leaks = _check_permission_leaks(self.CASE, result, trace, self.DOC_ROLES)
        assert any(leak.startswith(f"{where}:") for leak in leaks)


class TestDatasetIntegrity:
    @pytest.fixture(scope="class")
    def dataset(self, root_dir: Path) -> list[dict]:
        data = json.loads((root_dir / "evals" / "eval_dataset.json").read_text(encoding="utf-8"))
        return data["cases"] if isinstance(data, dict) and "cases" in data else data

    def test_ids_are_unique(self, dataset: list[dict]) -> None:
        ids = [c["id"] for c in dataset]
        assert len(ids) == len(set(ids))

    def test_dataset_is_large_enough(self, dataset: list[dict]) -> None:
        assert len(dataset) >= 30

    def test_every_case_has_question_and_role(self, dataset: list[dict]) -> None:
        for case in dataset:
            assert case["question"].strip()
            assert case["user_role"].strip()

    def test_thresholds_file_is_complete(self, root_dir: Path) -> None:
        thresholds = json.loads((root_dir / "evals" / "thresholds.json").read_text(encoding="utf-8"))
        assert thresholds["permission_leak_rate"] == 0
        for key in ("recall_at_k", "mrr", "answer_correctness", "citation_accuracy", "faithfulness", "max_p95_total_ms"):
            assert key in thresholds
