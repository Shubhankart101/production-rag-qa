"""Shared fixtures. The corpus index is built once per test session because embedding is the slow step."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from rag_pipeline import RAGPipeline

ROOT_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT_DIR / "data" / "documents"


@pytest.fixture(scope="session")
def root_dir() -> Path:
    return ROOT_DIR


@pytest.fixture(scope="session")
def docs_dir() -> Path:
    return DOCS_DIR


@pytest.fixture(scope="session")
def corpus_pipeline() -> "RAGPipeline":
    # Imported lazily so infra-only test runs do not need the ML dependencies.
    from rag_pipeline import RAGPipeline

    # EphemeralClient state is process-wide, so use a dedicated collection to stay isolated from other fixtures.
    pipeline = RAGPipeline(persist_dir=None, collection_name="corpus_session", use_reranker=False)
    pipeline.ingest(DOCS_DIR, chunking_strategy="structural")
    return pipeline
