"""HTTP service wrapping the permission-aware QA engine for container deployment."""

from __future__ import annotations

import hmac
import os
import re
import threading
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from qa_engine import QAEngine
from rag_pipeline import RAGPipeline


TRACE_ID_RE = re.compile(r"tr_[0-9a-f]{6}")


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    user_role: str = Field(min_length=1, max_length=64)


def build_engine() -> QAEngine:
    """Build the engine from environment configuration and ingest if the index is empty."""
    docs_dir = os.environ.get("RAG_DOCS_DIR", "data/documents")
    persist_dir = os.environ.get("RAG_INDEX_DIR") or None
    traces_dir = os.environ.get("RAG_TRACES_DIR") or None
    pipeline = RAGPipeline(persist_dir=persist_dir)
    if not pipeline.chunks:
        pipeline.ingest(Path(docs_dir))
    return QAEngine(pipeline=pipeline, traces_dir=traces_dir)


def create_app(engine: QAEngine | None = None) -> FastAPI:
    app = FastAPI(title="Production RAG Q&A", version="0.1.0")
    state: dict[str, Any] = {"engine": engine}

    build_lock = threading.Lock()

    def get_engine() -> QAEngine:
        if state["engine"] is None:
            with build_lock:
                if state["engine"] is None:
                    state["engine"] = build_engine()
        return state["engine"]

    def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
        expected = os.environ.get("API_KEY")
        if not expected:
            return
        if not x_api_key or not hmac.compare_digest(x_api_key, expected):
            raise HTTPException(status_code=401, detail="Invalid or missing API key")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> dict[str, Any]:
        eng = get_engine()
        return {"status": "ready", "chunks_indexed": len(eng.pipeline.chunks)}

    @app.post("/ask", dependencies=[Depends(require_api_key)])
    def ask(req: AskRequest) -> dict[str, Any]:
        return get_engine().answer_question(req.question, user_role=req.user_role)

    @app.get("/traces/{trace_id}", dependencies=[Depends(require_api_key)])
    def get_trace(trace_id: str) -> dict[str, Any]:
        # Traces embed prompts and retrieved text, so they are opt-in.
        if os.environ.get("ENABLE_TRACE_ENDPOINT", "").lower() != "true":
            raise HTTPException(status_code=404, detail="Not found")
        if not TRACE_ID_RE.fullmatch(trace_id):
            raise HTTPException(status_code=404, detail="Trace not found")
        trace = get_engine().get_trace(trace_id)
        if trace is None:
            raise HTTPException(status_code=404, detail="Trace not found")
        return trace

    return app


app = create_app()
