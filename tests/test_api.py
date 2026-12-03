"""HTTP contract tests for the FastAPI service."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import create_app
from qa_engine import QAEngine
from rag_pipeline import RAGPipeline

MEAL_Q = {"question": "What is the daily meal limit when travelling?", "user_role": "employee"}


@pytest.fixture()
def engine(corpus_pipeline: RAGPipeline, tmp_path: Path) -> QAEngine:
    return QAEngine(pipeline=corpus_pipeline, traces_dir=tmp_path)


@pytest.fixture()
def client(engine: QAEngine, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("ENABLE_TRACE_ENDPOINT", raising=False)
    return TestClient(create_app(engine))


class TestHealth:
    def test_healthz_does_not_build_the_engine(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def boom() -> QAEngine:
            raise AssertionError("engine must not be built for liveness")

        monkeypatch.setattr("api.build_engine", boom)
        assert TestClient(create_app()).get("/healthz").json() == {"status": "ok"}

    def test_readyz_reports_chunk_count(self, client: TestClient, engine: QAEngine) -> None:
        body = client.get("/readyz").json()
        assert body["status"] == "ready"
        assert body["chunks_indexed"] == len(engine.pipeline.chunks) > 0

    def test_engine_is_built_once_lazily(self, monkeypatch: pytest.MonkeyPatch, engine: QAEngine) -> None:
        calls: list[int] = []

        def fake_build() -> QAEngine:
            calls.append(1)
            return engine

        monkeypatch.setattr("api.build_engine", fake_build)
        c = TestClient(create_app())
        for _ in range(3):
            assert c.get("/readyz").status_code == 200
        assert len(calls) == 1


class TestAsk:
    def test_returns_grounded_cited_answer(self, client: TestClient) -> None:
        r = client.post("/ask", json=MEAL_Q)
        assert r.status_code == 200
        body = r.json()
        assert body["grounded"] is True and "$75" in body["answer"]
        assert body["citations"][0]["doc_id"] == "hr_travel_policy"
        assert body["trace_id"].startswith("tr_")

    def test_rbac_applies_over_http(self, client: TestClient) -> None:
        intern = client.post("/ask", json={"question": "What was Q3 revenue?", "user_role": "intern"}).json()
        manager = client.post("/ask", json={"question": "What was Q3 revenue?", "user_role": "finance_manager"}).json()
        assert intern["grounded"] is False and "48.6" not in intern["answer"]
        assert manager["grounded"] is True and "$48.6 million" in manager["answer"]

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"question": "x"},
            {"user_role": "employee"},
            {"question": "", "user_role": "employee"},
            {"question": "x", "user_role": ""},
            {"question": "x" * 2001, "user_role": "employee"},
            {"question": "x", "user_role": "r" * 65},
        ],
    )
    def test_invalid_payloads_are_rejected(self, client: TestClient, payload: dict) -> None:
        assert client.post("/ask", json=payload).status_code == 422

    def test_get_not_allowed(self, client: TestClient) -> None:
        assert client.get("/ask").status_code == 405


class TestApiKey:
    def test_key_required_when_configured(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("API_KEY", "s3cret")
        assert client.post("/ask", json=MEAL_Q).status_code == 401
        assert client.post("/ask", json=MEAL_Q, headers={"X-API-Key": "wrong"}).status_code == 401
        assert client.post("/ask", json=MEAL_Q, headers={"X-API-Key": "s3cret"}).status_code == 200

    def test_health_endpoints_stay_open(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("API_KEY", "s3cret")
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 200

    def test_no_key_configured_means_open(self, client: TestClient) -> None:
        assert client.post("/ask", json=MEAL_Q).status_code == 200


class TestTraceEndpoint:
    def test_disabled_by_default(self, client: TestClient) -> None:
        trace_id = client.post("/ask", json=MEAL_Q).json()["trace_id"]
        assert client.get(f"/traces/{trace_id}").status_code == 404

    def test_enabled_returns_trace(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ENABLE_TRACE_ENDPOINT", "true")
        trace_id = client.post("/ask", json=MEAL_Q).json()["trace_id"]
        r = client.get(f"/traces/{trace_id}")
        assert r.status_code == 200 and r.json()["trace_id"] == trace_id

    def test_unknown_trace_is_404(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ENABLE_TRACE_ENDPOINT", "true")
        assert client.get("/traces/tr_abcdef").status_code == 404

    @pytest.mark.parametrize("bad", ["..", "tr_ZZZZZZ", "tr_12345", "tr_1234567", "etc", "tr_abcdef.json"])
    def test_malformed_ids_never_reach_the_filesystem(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch, engine: QAEngine, bad: str
    ) -> None:
        monkeypatch.setenv("ENABLE_TRACE_ENDPOINT", "true")
        called: list[str] = []
        monkeypatch.setattr(engine, "get_trace", lambda tid: called.append(tid))
        assert client.get(f"/traces/{bad}").status_code == 404
        assert called == []

    def test_trace_endpoint_honours_api_key(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ENABLE_TRACE_ENDPOINT", "true")
        monkeypatch.setenv("API_KEY", "k")
        assert client.get("/traces/tr_abcdef").status_code == 401
