"""Measuring an uploaded document (ADR 0014): the grid's configurations on one document
the user brings, with questions and evidence the user writes.

Retrieval is measured on every configuration with no model call (stage 1 on an in-memory
store); generation and the judges run on one chosen configuration, within the grid's call
budget. Nothing is written: the result is ad hoc, never a run, never in the report, and not
comparable with the benchmark (another document, unreviewed questions, no coverage judge).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from ragbench.config import GridConfig, RunConfig
from ragbench.embeddings import CachedEmbedder
from ragbench.errors import ErrorCode, RagbenchError
from ragbench.golden import Evidence, EvidenceNotFound, Question, locate_evidence
from ragbench.ingest import FORMATS, Document, document_from_text
from ragbench.llm import LLMClient
from ragbench.metrics.judge import Judge
from ragbench.metrics.quality import question_quality
from ragbench.metrics.stats import Interval, bootstrap
from ragbench.runner.stage1 import run_retrieval
from ragbench.runner.units import UnitPending, evaluate_unit
from ragbench.store.memory import MemoryStore

DOC_ID = "documento"  # never the file's name: it is user text and reaches the prompt
CALLS_PER_QUESTION = 3  # generation, abstention and faithfulness judges (first attempts)
MAX_QUESTION_CHARS = 1000  # as POST /ask: the question and its evidence reach paid prompts
MAX_EVIDENCE_CHARS = 2000
RETRIEVAL_METRICS = ("recall", "hit", "mrr")


class UploadRejected(RagbenchError):
    """The upload cannot be measured; `question` is the 1-based question at fault, if any."""

    def __init__(self, code: ErrorCode, question: int | None = None) -> None:
        super().__init__(code, f"question {question}" if question else "")
        self.question = question


@dataclass(frozen=True)
class AdhocQuestion:
    text: str
    evidence: str = ""  # quoted from the document; empty: the document cannot answer it


def read_upload(name: str, raw: bytes, max_bytes: int) -> Document:
    """A .md, .txt or .html file in UTF-8, within the limit, with some text."""
    if len(raw) > max_bytes:
        raise UploadRejected("upload_too_large")
    fmt = FORMATS.get(PurePosixPath(name).suffix.lower())
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UploadRejected("upload_invalid") from None
    doc = document_from_text(DOC_ID, text, fmt, "upload") if fmt else None
    if doc is None or not doc.text:
        raise UploadRejected("upload_invalid")
    return doc


def measure(
    doc: Document,
    questions: Sequence[AdhocQuestion],
    grid: GridConfig,
    embedder: CachedEmbedder,
    llm: LLMClient | None = None,
    generate_with: str | None = None,
) -> dict[str, Any]:
    """Every check runs before the first embedding or call."""
    golden = _as_questions(questions, doc)
    config = _generation_config(grid, generate_with, llm, len(golden))
    docs = {DOC_ID: doc}
    rows = run_retrieval(grid, golden, docs, embedder, MemoryStore())
    return {
        "chars": len(doc.text),
        "questions": [
            {"n": n, "text": q.question, "answerable": q.answerable}
            for n, q in enumerate(golden, 1)
        ],
        "retrieval": [_retrieval(c, rows, grid.seed) for c in grid.run_configs()],
        "generation": (
            None
            if config is None or llm is None
            else _generation(config, rows, golden, docs, grid, llm)
        ),
    }


def _as_questions(questions: Sequence[AdhocQuestion], doc: Document) -> list[Question]:
    if not questions:
        raise UploadRejected("upload_invalid")
    golden = []
    for n, q in enumerate(questions, 1):
        if not q.text.strip() or len(q.text) > MAX_QUESTION_CHARS:
            raise UploadRejected("upload_invalid", n)
        if len(q.evidence) > MAX_EVIDENCE_CHARS:
            raise UploadRejected("upload_invalid", n)
        evidence = [Evidence(doc=DOC_ID, quote=q.evidence)] if q.evidence.strip() else []
        golden.append(
            Question(
                id=f"q{n:03d}",
                question=q.text.strip(),
                category="factual" if evidence else "nao_respondivel",
                answerable=bool(evidence),
                evidence=evidence,
                split="dev",
            )
        )
        try:
            locate_evidence(golden[-1], {DOC_ID: doc})
        except EvidenceNotFound:
            raise UploadRejected("evidence_not_found", n) from None
    return golden


def _generation_config(
    grid: GridConfig, config_id: str | None, llm: LLMClient | None, questions: int
) -> RunConfig | None:
    if config_id is None:
        return None
    chosen = next((c for c in grid.run_configs() if c.config_id == config_id), None)
    if chosen is None:
        raise UploadRejected("upload_invalid")
    if llm is None:
        raise RagbenchError("config_missing", "set LLM_BASE_URL and LLM_API_KEY to generate")
    if CALLS_PER_QUESTION * questions > grid.limits.max_calls:
        raise RagbenchError("budget_exceeded")
    return chosen


def _retrieval(config: RunConfig, rows: Sequence[Mapping[str, Any]], seed: int) -> dict[str, Any]:
    scores = [r["retrieval"] for r in rows if r["config_id"] == config.config_id]
    return {
        "config_id": config.config_id,
        "per_question": [None if s is None else s["recall"] for s in scores],
    } | {m: bootstrap([s[m] for s in scores if s is not None], seed) for m in RETRIEVAL_METRICS}


def _generation(
    config: RunConfig,
    rows: Sequence[Mapping[str, Any]],
    golden: Sequence[Question],
    docs: Mapping[str, Document],
    grid: GridConfig,
    llm: LLMClient,
) -> dict[str, Any]:
    """Questions in order; a provider that stops answering ends generation with its code,
    keeping the questions already judged."""
    judge = Judge(llm, grid.judge)
    mine = {r["question_id"]: r for r in rows if r["config_id"] == config.config_id}
    done: list[dict[str, Any]] = []
    error: ErrorCode | None = None
    for n, q in enumerate(golden, 1):
        try:
            unit = evaluate_unit(mine[q.id], q, docs, grid.generator, llm, judge)
        except UnitPending as pending:
            error = pending.code
            break
        done.append({"n": n, **unit, "quality": question_quality(unit)})
    return {
        "config_id": config.config_id,
        "error": error,
        "rows": done,
        "quality": bootstrap([r["quality"] for r in done if r["quality"] is not None], grid.seed),
        "errors": sum(1 for r in done if any(r["errors"].values())),
    } | {m: _mean(done, m, grid.seed) for m in ("faithfulness", "correct_abstention",
                                                "false_abstention")}  # fmt: skip


def _mean(rows: Sequence[Mapping[str, Any]], metric: str, seed: int) -> Interval | None:
    """A failed generation's row holds only the question's applicable metrics."""
    values = [r["scores"].get(metric) for r in rows]
    return bootstrap([v for v in values if v is not None], seed)
