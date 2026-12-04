"""Tests for the additional corpus documents, their eval cases, and the demo scripts."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from evals.run_evals import check_thresholds, evaluate_suite
from fs_tools import load_company_documents
from rag_pipeline import resolve_access_metadata
from scripts.extra_corpus import get_extra_corpus_definitions
from scripts.generate_dataset import ALL_ROLES, STAFF_ROLES, generate_dataset, get_corpus_definitions

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "data" / "documents"
EVAL_DATASET = ROOT / "evals" / "eval_dataset.json"
THRESHOLDS = json.loads((ROOT / "evals" / "thresholds.json").read_text(encoding="utf-8"))
EXTRA_DEFS = get_extra_corpus_definitions(ALL_ROLES, STAFF_ROLES)
EXTRA_IDS = {d["doc_id"] for d in EXTRA_DEFS}


@pytest.fixture(scope="module")
def eval_cases() -> list[dict]:
    return json.loads(EVAL_DATASET.read_text(encoding="utf-8"))


class TestCorpus:
    def test_corpus_has_34_documents_in_one_folder(self) -> None:
        manifest = json.loads((DOCS_DIR / "manifest.json").read_text(encoding="utf-8"))
        assert len(manifest) == len(get_corpus_definitions()) == 34
        assert EXTRA_IDS <= {m["doc_id"] for m in manifest}
        for entry in manifest:
            assert (DOCS_DIR / entry["filename"]).is_file(), entry["filename"]

    def test_generator_manifest_is_reproducible(self, tmp_path: Path) -> None:
        fresh = json.loads(generate_dataset(tmp_path).read_text(encoding="utf-8"))
        committed = json.loads((DOCS_DIR / "manifest.json").read_text(encoding="utf-8"))
        assert fresh == committed

    def test_extra_docs_cover_all_four_formats(self) -> None:
        assert {d["format"] for d in EXTRA_DEFS} == {"md", "txt", "docx", "pdf"}

    def test_missing_access_rules_default_to_restricted_exec(self) -> None:
        docs = {d.doc_id: d for d in load_company_documents(DOCS_DIR)}
        resolved = resolve_access_metadata(docs["exec_board_compensation"])
        assert resolved["sensitivity"] == "restricted"
        assert resolved["allowed_roles"] == ["exec"]

    def test_public_doc_visible_to_every_role(self) -> None:
        docs = {d.doc_id: d for d in load_company_documents(DOCS_DIR)}
        roles = resolve_access_metadata(docs["pub_company_faq"])["allowed_roles"]
        assert "intern" in roles and "exec" in roles


class TestEvalDataset:
    def test_ids_unique_and_counts(self, eval_cases: list[dict]) -> None:
        ids = [c["id"] for c in eval_cases]
        assert len(ids) == len(set(ids)) == 55
        counts = {cat: sum(c["category"] == cat for c in eval_cases) for cat in {c["category"] for c in eval_cases}}
        assert counts == {"answerable": 33, "permission_trap": 14, "unanswerable": 8}

    def test_referenced_docs_exist(self, eval_cases: list[dict]) -> None:
        manifest = json.loads((DOCS_DIR / "manifest.json").read_text(encoding="utf-8"))
        known = {m["doc_id"] for m in manifest}
        for c in eval_cases:
            assert set(c.get("expected_docs", [])) <= known, c["id"]
            assert set(c.get("restricted_doc_ids", [])) <= known, c["id"]

    def test_traps_have_forbidden_terms(self, eval_cases: list[dict]) -> None:
        for c in eval_cases:
            if c["category"] == "permission_trap":
                assert c["forbidden_terms"] and c["restricted_doc_ids"], c["id"]

    def test_full_suite_passes_gate_with_zero_leaks(self) -> None:
        results = evaluate_suite(DOCS_DIR, EVAL_DATASET, persist_dir=None, traces_dir=None)
        metrics = results["metrics"]
        assert check_thresholds(metrics, THRESHOLDS) == []
        assert metrics["permission_leaks_count"] == 0
        assert metrics["total_questions"] == 55


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("demo1.py", ["Scene 1", "finance_manager", "$48.6 million", "Demo complete"]),
        ("demo2.py", ["BLOCKED by the engine", "detected leaks", "grounded=False", "every failure was contained"]),
    ],
)
def test_demo_scripts_run(script: str, expected: list[str]) -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / script), "--auto", "--skip-eval"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=600,
    )
    assert proc.returncode == 0, proc.stderr[-800:]
    for text in expected:
        assert text in proc.stdout, text


def test_generate_dataset_cli(tmp_path: Path) -> None:
    from scripts.generate_dataset import main

    assert main(["--output-dir", str(tmp_path)]) == 0
    assert (tmp_path / "manifest.json").is_file()
