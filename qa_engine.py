"""Part B: Cited Q&A engine, permission-aware prompting, grounded refusal, and full tracing."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from rag_pipeline import RAGPipeline, RetrievalResult, RetrievedChunk, _get_reranker

REFUSAL_ANSWER = "I don't have enough information to answer that."

SYSTEM_PROMPT = (
    "You are a strictly grounded company Q&A assistant. "
    "Answer the user's question using ONLY facts explicitly stated in the Context blocks below. "
    "Cite every claim inline with bracketed numeric references such as [1] or [2] corresponding to the Context blocks. "
    f'If the Context does not contain enough information to answer the question, reply with the exact sentence: "{REFUSAL_ANSWER}" '
    "Never guess, extrapolate across different time periods or categories, or reveal restricted information not in Context."
)

# Matches decimal-safe sentence boundaries (does not split $0.67, 78.4%, v4.12.3, etc.)
SENTENCE_SPLIT_RE = re.compile(r"(?<!\d)(?<=[.!?])\s+(?=[A-Z0-9$])")
PDF_TABLE_ROW_ID_RE = re.compile(r"^(?:L[1-9]|CC\d+\.\d+|SEV-[1-4])$", re.IGNORECASE)
EXPLICIT_ID_RE = re.compile(
    r"\b(?:q[1-4]|20\d{2}|19\d{2}|sev-[1-4]|l[1-9]|asc\s*\d+|cc\d+\.\d+|err-\d+|20\d{2}-cv-\d+)\b",
    re.IGNORECASE,
)
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "company", "day", "days", "do",
    "does", "employee", "employees", "for", "from", "get", "how", "i", "in", "is", "it",
    "limit", "long", "many", "may", "much", "must", "my", "of", "on", "or", "our", "per",
    "policy", "received", "report", "required", "should", "soon", "spend", "staff", "take",
    "that", "the", "their", "them", "there", "this", "to", "under", "up", "was", "we",
    "what", "when", "where", "which", "who", "why", "will", "with", "work", "year", "years",
}


def _is_pdf_table_line(line: str) -> bool:
    """Detect single-row tabular lines extracted from PDFs without splitting wrapped prose."""
    stripped = line.strip()
    if not stripped or ". " in stripped or stripped.endswith((".", "!", "?")):
        return False
    has_metric = bool(re.search(r"(?:\$[\d,]+|\d+%|\bL[1-9]\b|\bSEV-[1-4]\b|\bCC\d+\.\d+\b)", stripped))
    return has_metric and len(stripped) <= 85


def _extract_candidate_units(chunk: RetrievedChunk) -> list[str]:
    """Split a chunk excerpt into clean atomic sentences and formatted table rows."""
    units: list[str] = []
    lines = [ln.strip() for ln in chunk.excerpt.splitlines() if ln.strip()]

    # PDF extraction can flatten a table into one line per cell. Rebuild rows
    # whose first cell is a stable identifier so related values stay together.
    pdf_table_rows: list[str] = []
    pdf_headers: list[str] = []
    for idx, line in enumerate(lines):
        if not PDF_TABLE_ROW_ID_RE.fullmatch(line):
            continue
        if not pdf_headers:
            header_lines: list[str] = []
            cursor = idx - 1
            while (
                cursor >= 0
                and not PDF_TABLE_ROW_ID_RE.fullmatch(lines[cursor])
                and not lines[cursor].endswith((".", "!", "?"))
            ):
                header_lines.append(lines[cursor])
                cursor -= 1
            pdf_headers = list(reversed(header_lines))

        row = [line]
        for following in lines[idx + 1 :]:
            if PDF_TABLE_ROW_ID_RE.fullmatch(following) or following.endswith((".", "!", "?")):
                break
            row.append(following)
        if len(row) > 1:
            if len(pdf_headers) == len(row):
                pdf_table_rows.append("; ".join(f"{header}: {value}" for header, value in zip(pdf_headers, row)))
            else:
                pdf_table_rows.append("; ".join(row))

    # Group Markdown pipe tables vs prose paragraphs vs PDF tabular lines
    prose_lines: list[str] = []
    table_headers: list[str] | None = None

    def flush_prose() -> None:
        if not prose_lines:
            return
        joined = " ".join(prose_lines)
        prose_lines.clear()
        for sent in SENTENCE_SPLIT_RE.split(joined):
            clean = sent.strip()
            if clean:
                units.append(clean)

    # Newer pypdf releases keep a whole table row on one line, so the header
    # line is the only place the column names live; keep it with each row.
    row_header = ""
    for idx, line in enumerate(lines[:-1]):
        nxt = lines[idx + 1]
        if (
            _is_pdf_table_line(nxt)
            and PDF_TABLE_ROW_ID_RE.fullmatch(nxt.split()[0])
            and not _is_pdf_table_line(line)
            and not re.search(r"\d", line)
            and len(line.split()) >= 3
            and not line.endswith((".", "!", "?"))
        ):
            row_header = line
            break

    for line in lines:
        if line.startswith("|") and line.endswith("|"):
            flush_prose()
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(set(c) <= {"-", ":"} for c in cells if c):
                continue
            if table_headers is None:
                table_headers = cells
            else:
                pairs = [f"{h}: {v}" for h, v in zip(table_headers, cells) if h and v]
                if pairs:
                    units.append("; ".join(pairs) + ".")
        elif _is_pdf_table_line(line):
            flush_prose()
            row = line if line.endswith(".") else f"{line}."
            if row_header and PDF_TABLE_ROW_ID_RE.fullmatch(line.split()[0]):
                row = f"{row} (Columns: {row_header})"
            units.append(row)
        else:
            table_headers = None
            prose_lines.append(line)

    flush_prose()
    units.extend(pdf_table_rows)
    return units or [chunk.excerpt.strip()]


def _extract_explicit_identifiers(text: str) -> set[str]:
    return {re.sub(r"\s+", "", m.group(0).lower()) for m in EXPLICIT_ID_RE.finditer(text)}


def _content_tokens(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {t for t in tokens if len(t) >= 3 and t not in STOPWORDS}


def build_prompt(question: str, chunks: list[RetrievedChunk]) -> str:
    """Format strictly permission-filtered context blocks into the LLM prompt."""
    if not chunks:
        return (
            f"System: {SYSTEM_PROMPT}\n\n"
            "Context:\n<NO_AUTHORIZED_CONTEXT_RETRIEVED>\n\n"
            f"Question: {question}"
        )

    ctx_blocks = []
    for idx, chunk in enumerate(chunks, start=1):
        ctx_blocks.append(
            f"[{idx}] doc_id={chunk.doc_id} | chunk_id={chunk.chunk_id} | "
            f'title="{chunk.title}" | section="{chunk.heading_path}"\n{chunk.excerpt}'
        )
    context_str = "\n\n".join(ctx_blocks)
    return f"System: {SYSTEM_PROMPT}\n\nContext:\n{context_str}\n\nQuestion: {question}"


class QAEngine:
    """Permission-aware cited Q&A engine with full stage tracing."""

    def __init__(
        self,
        pipeline: RAGPipeline | None = None,
        persist_dir: Path | str = ".rag_index",
        traces_dir: Path | str | None = "traces",
        llm_provider: str = "auto",
        openai_model: str = "gpt-4o-mini",
        llm_fn: Callable[[str], str] | None = None,
        min_chunk_score: float = 0.0,
        min_unit_score: float = 1.8,
    ) -> None:
        self.pipeline = pipeline or RAGPipeline(persist_dir=persist_dir)
        self.traces_dir = Path(traces_dir) if traces_dir else None
        if self.traces_dir:
            self.traces_dir.mkdir(parents=True, exist_ok=True)
        self.llm_provider = llm_provider.lower()
        self.openai_model = openai_model
        self.llm_fn = llm_fn
        self.min_chunk_score = min_chunk_score
        self.min_unit_score = min_unit_score
        self.traces: dict[str, dict[str, Any]] = {}

    def _should_use_openai(self) -> bool:
        if self.llm_fn is not None:
            return True
        if self.llm_provider == "openai":
            return True
        if self.llm_provider == "auto" and os.environ.get("OPENAI_API_KEY"):
            return True
        return False

    def _call_openai(self, prompt: str) -> str:
        if self.llm_fn is not None:
            return self.llm_fn(prompt)
        from openai import OpenAI

        client = OpenAI()
        resp = client.chat.completions.create(
            model=self.openai_model,
            temperature=0.0,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt.split("Context:\n", 1)[-1]},
            ],
        )
        return (resp.choices[0].message.content or "").strip()

    def _passes_grounding_guards(self, question: str, evidence_text: str, unit_score: float) -> bool:
        """Reject near-miss period/entity mismatches and weak lexical traps."""
        # 1. Explicit identifier guard (e.g. Q4 vs Q3, 2025 vs 2026, L4 vs L5, SEV-1)
        q_ids = _extract_explicit_identifiers(question)
        if q_ids:
            ev_norm = re.sub(r"\s+", "", evidence_text.lower())
            ev_tokens = set(re.findall(r"[a-z0-9\-]+", evidence_text.lower()))
            for qid in q_ids:
                if qid not in ev_tokens and qid not in ev_norm:
                    return False

        # 2. Specific subject-anchor guard for near-miss topics (e.g. bereavement vs parental leave)
        q_content = _content_tokens(question)
        ev_content = _content_tokens(evidence_text)
        overlap = q_content & ev_content
        if unit_score < 4.5 and len(q_content) >= 2 and not overlap:
            return False

        # Even if generic words like "leave" overlap, reject when a salient rare domain noun is missing
        # and CrossEncoder confidence isn't overwhelmingly strong.
        if unit_score < 3.0 and len(overlap) < min(2, len(q_content)):
            return False

        return unit_score >= self.min_unit_score

    def _synthesize_grounded_answer(
        self,
        question: str,
        chunks: list[RetrievedChunk],
    ) -> tuple[str, list[dict[str, Any]], bool]:
        """Generate a faithful, cited answer from authorized chunks using CrossEncoder verification."""
        if not chunks:
            return REFUSAL_ANSWER, [], False

        reranker = _get_reranker()
        chunk_scores = [float(s) for s in reranker.predict([(question, c.indexed_text) for c in chunks])]

        best_chunk_idx = max(range(len(chunks)), key=lambda i: chunk_scores[i])
        if chunk_scores[best_chunk_idx] < self.min_chunk_score:
            return REFUSAL_ANSWER, [], False

        # Evaluate atomic units (sentences / formatted table rows) across top relevant chunks
        candidate_pairs: list[tuple[int, RetrievedChunk, str]] = []
        for idx, (chunk, c_score) in enumerate(zip(chunks, chunk_scores)):
            if c_score >= self.min_chunk_score - 1.5 or idx == best_chunk_idx:
                for unit in _extract_candidate_units(chunk):
                    candidate_pairs.append((idx, chunk, unit))

        if not candidate_pairs:
            return REFUSAL_ANSWER, [], False

        unit_scores = [
            float(s)
            for s in reranker.predict([(question, f"{c.title} | {c.heading_path}: {u}") for _, c, u in candidate_pairs])
        ]
        ranked_units = sorted(
            zip(unit_scores, candidate_pairs),
            key=lambda item: item[0],
            reverse=True,
        )

        best_score, (_, best_chunk, best_unit) = ranked_units[0]
        evidence_context = f"{best_chunk.title} {best_chunk.heading_path} {best_unit}"
        if not self._passes_grounding_guards(question, evidence_context, best_score):
            return REFUSAL_ANSWER, [], False

        # Select top 1-2 supporting non-duplicate units
        selected: list[tuple[RetrievedChunk, str]] = [(best_chunk, best_unit)]
        seen_units = {best_unit}
        for u_score, (_, u_chunk, u_text) in ranked_units[1:]:
            if len(selected) >= 2:
                break
            if u_text in seen_units:
                continue
            if u_score >= max(self.min_unit_score + 0.5, best_score - 2.0):
                u_ctx = f"{u_chunk.title} {u_chunk.heading_path} {u_text}"
                if self._passes_grounding_guards(question, u_ctx, u_score):
                    selected.append((u_chunk, u_text))
                    seen_units.add(u_text)

        # Assign compact sequential [ref] numbers (1, 2, ...) for cited chunks
        chunk_ref_map: dict[str, int] = {}
        citations: list[dict[str, Any]] = []
        answer_parts: list[str] = []

        for chunk, unit in selected:
            if chunk.chunk_id not in chunk_ref_map:
                ref_num = len(citations) + 1
                chunk_ref_map[chunk.chunk_id] = ref_num
                citations.append(
                    {
                        "ref": ref_num,
                        "doc_id": chunk.doc_id,
                        "title": chunk.title,
                        "chunk_id": chunk.chunk_id,
                        "excerpt": chunk.excerpt,
                    }
                )
            ref_num = chunk_ref_map[chunk.chunk_id]
            clean_unit = unit.rstrip()
            if clean_unit.endswith((".", "!", "?")):
                punct = clean_unit[-1]
                answer_parts.append(f"{clean_unit[:-1]} [{ref_num}]{punct}")
            else:
                answer_parts.append(f"{clean_unit} [{ref_num}].")

        return " ".join(answer_parts), citations, True

    def _parse_llm_citations(
        self,
        raw_answer: str,
        chunks: list[RetrievedChunk],
    ) -> tuple[str, list[dict[str, Any]], bool]:
        if not raw_answer or "don't have enough information" in raw_answer.lower():
            return REFUSAL_ANSWER, [], False

        refs_found: list[int] = []
        for match in re.finditer(r"\[(\d+)\]", raw_answer):
            num = int(match.group(1))
            if 1 <= num <= len(chunks) and num not in refs_found:
                refs_found.append(num)

        if not refs_found:
            return REFUSAL_ANSWER, [], False

        citations = [
            {
                "ref": num,
                "doc_id": chunks[num - 1].doc_id,
                "title": chunks[num - 1].title,
                "chunk_id": chunks[num - 1].chunk_id,
                "excerpt": chunks[num - 1].excerpt,
            }
            for num in refs_found
        ]
        return raw_answer.strip(), citations, True

    def _record_trace(self, trace: dict[str, Any]) -> None:
        trace_id = trace["trace_id"]
        self.traces[trace_id] = trace
        if self.traces_dir:
            (self.traces_dir / f"{trace_id}.json").write_text(
                json.dumps(trace, indent=2) + "\n", encoding="utf-8"
            )
            with (self.traces_dir / "traces.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(trace) + "\n")

    def get_trace(self, trace_id: str) -> dict[str, Any] | None:
        """Retrieve a recorded trace by trace_id from memory or disk."""
        if trace_id in self.traces:
            return self.traces[trace_id]
        if self.traces_dir:
            trace_file = self.traces_dir / f"{trace_id}.json"
            if trace_file.is_file():
                return json.loads(trace_file.read_text(encoding="utf-8"))
        return None

    def answer_question(
        self,
        question: str,
        user_role: str,
        top_k: int = 5,
        mode: str = "hybrid",
        use_reranker: bool | None = None,
    ) -> dict[str, Any]:
        """Execute permission-filtered retrieval, grounded answer generation, and end-to-end tracing."""
        t_total_start = time.perf_counter()
        trace_id = f"tr_{uuid.uuid4().hex[:6]}"

        # 1. Permission-aware retrieval BEFORE any context touches the prompt/model
        retrieval: RetrievalResult = self.pipeline.retrieve(
            query=question,
            user_role=user_role,
            top_k=top_k,
            mode=mode,
            use_reranker=use_reranker,
        )
        normalized_role = (user_role or "").strip().lower()
        for chunk in retrieval.chunks:
            if normalized_role not in chunk.allowed_roles:
                raise PermissionError(
                    f"Unauthorized chunk {chunk.chunk_id} surfaced for role {normalized_role}"
                )

        # 2. Prompt construction strictly over authorized chunks
        t_prompt_start = time.perf_counter()
        prompt = build_prompt(question, retrieval.chunks)
        prompt_ms = round((time.perf_counter() - t_prompt_start) * 1000.0, 2)

        # 3. Answer generation with strict grounding and zero-leak refusal
        t_gen_start = time.perf_counter()
        if not retrieval.chunks:
            answer, citations, grounded = REFUSAL_ANSWER, [], False
        elif self._should_use_openai():
            raw_answer = self._call_openai(prompt)
            answer, citations, grounded = self._parse_llm_citations(raw_answer, retrieval.chunks)
        else:
            answer, citations, grounded = self._synthesize_grounded_answer(question, retrieval.chunks)
        generation_ms = round((time.perf_counter() - t_gen_start) * 1000.0, 2)

        total_ms = round((time.perf_counter() - t_total_start) * 1000.0, 2)
        stage_latencies = {
            **retrieval.stage_latencies_ms,
            "prompt_build_ms": prompt_ms,
            "generation_ms": generation_ms,
            "total_ms": total_ms,
        }

        response = {
            "question": question,
            "user_role": user_role,
            "answer": answer,
            "citations": citations,
            "grounded": grounded,
            "trace_id": trace_id,
        }

        trace_record = {
            "trace_id": trace_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "question": question,
            "user_role": user_role,
            "access_filters_applied": {
                "vector_where": retrieval.access_filter,
                "bm25_pre_filter": f"role == '{retrieval.user_role}' in chunk.allowed_roles",
            },
            "retrieved_chunks": [
                {
                    "rank": c.rank,
                    "chunk_id": c.chunk_id,
                    "doc_id": c.doc_id,
                    "title": c.title,
                    "department": c.department,
                    "sensitivity": c.sensitivity,
                    "heading_path": c.heading_path,
                    "semantic_score": c.semantic_score,
                    "keyword_score": c.keyword_score,
                    "rrf_score": c.rrf_score,
                    "rerank_score": c.rerank_score,
                    "excerpt": c.excerpt,
                }
                for c in retrieval.chunks
            ],
            "prompt_sent_to_model": prompt,
            "final_answer": answer,
            "citations": citations,
            "grounded": grounded,
            "latency_ms": stage_latencies,
        }
        self._record_trace(trace_record)
        return response


def _main() -> None:
    parser = argparse.ArgumentParser(description="Ask a permission-aware question with cited output.")
    parser.add_argument("--question", required=True, help="Question to ask.")
    parser.add_argument("--role", required=True, help="Caller role (e.g. intern, employee, finance_manager, exec).")
    parser.add_argument("--persist", default=".rag_index", help="Persisted index path.")
    parser.add_argument("--traces", default="traces", help="Trace output directory.")
    parser.add_argument("--mode", default="hybrid", choices=["hybrid", "semantic", "keyword"])
    parser.add_argument("--rerank", action="store_true", help="Enable CrossEncoder reranking during retrieval.")
    parser.add_argument("--show-trace", action="store_true", help="Also print the full recorded trace.")
    args = parser.parse_args()

    pipeline = RAGPipeline(persist_dir=args.persist, use_reranker=args.rerank)
    engine = QAEngine(pipeline=pipeline, traces_dir=args.traces)
    result = engine.answer_question(args.question, user_role=args.role, mode=args.mode)
    print(json.dumps(result, indent=2))
    if args.show_trace:
        print("\n--- TRACE ---")
        print(json.dumps(engine.get_trace(result["trace_id"]), indent=2))


if __name__ == "__main__":
    _main()
