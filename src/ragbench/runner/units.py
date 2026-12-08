"""Stage 2, one unit = (config, question): generate, judge, score, build the row.

Content failures (the model answered, but not usefully) are written into the row as
codes. Availability failures (rate limit, timeout, 5xx, connection, auth, bad request)
raise `UnitPending`: the unit is not written and runs again on resume.
"""

from collections.abc import Callable, Mapping
from dataclasses import asdict
from typing import Any

from ragbench.chunking import Chunk
from ragbench.config import GeneratorConfig
from ragbench.errors import ErrorCode
from ragbench.generate import generate
from ragbench.golden import Question
from ragbench.ingest import Document
from ragbench.llm import LLMClient, LLMError
from ragbench.metrics.judge import Judge, JudgeResult, abstention_scores
from ragbench.store.base import ScoredChunk

CONTENT_FAILURES: frozenset[ErrorCode] = frozenset({"llm_truncated", "llm_empty_answer"})


class UnitPending(Exception):
    def __init__(self, code: ErrorCode) -> None:
        super().__init__(code)
        self.code = code


def applicable_metrics(q: Question) -> tuple[str, ...]:
    if q.answerable:
        return ("faithfulness", "coverage", "false_abstention")
    return ("faithfulness", "correct_abstention")


def hits_from_row(row: Mapping[str, Any], docs: Mapping[str, Document]) -> list[ScoredChunk]:
    """Rebuild retrieved passages from their offsets (the truth of a chunk)."""
    hits = []
    for r in row["retrieved"]:
        text = docs[r["doc"]].text[r["start"] : r["end"]]
        hits.append(ScoredChunk(Chunk(r["doc"], r["start"], r["end"], text), r["score"]))
    return hits


def _judged(call: Callable[[], JudgeResult]) -> JudgeResult:
    try:
        return call()
    except LLMError as error:
        if error.code in CONTENT_FAILURES:
            return JudgeResult(None, error.code)
        raise UnitPending(error.code) from None


def _judge_block(result: JudgeResult | None) -> dict[str, Any] | None:
    if result is None:
        return None
    return {"score": result.score, "error": result.error, "verdict": result.verdict,
            "usage": asdict(result.usage)}  # fmt: skip


def evaluate_unit(
    retrieval_row: Mapping[str, Any],
    question: Question,
    docs: Mapping[str, Document],
    generator: GeneratorConfig,
    llm: LLMClient,
    judge: Judge,
) -> dict[str, Any]:
    hits = hits_from_row(retrieval_row, docs)
    base = {
        "config_id": retrieval_row["config_id"],
        "question_id": question.id,
        "split": question.split,
        "category": question.category,
        "answerable": question.answerable,
        "question": question.question,
        "expected_answer": question.expected_answer,
        "key_points": question.key_points,
        "evidence": retrieval_row["evidence"],
        "retrieved": [
            {**r, "text": h.chunk.text}
            for r, h in zip(retrieval_row["retrieved"], hits, strict=True)
        ],
        "context_chars": sum(len(h.chunk.text) for h in hits),
    }
    metrics = applicable_metrics(question)
    try:
        answer = generate(question.question, hits, llm, generator)
    except LLMError as error:
        if error.code not in CONTENT_FAILURES:
            raise UnitPending(error.code) from None
        return {
            **base,
            "answer": None,
            "citations": [],
            "generation": {"model": None, "input_tokens": 0, "output_tokens": 0,
                           "latency_ms": None, "cached": False, "error": error.code},
            "judges": {},
            "scores": dict.fromkeys(metrics),
            "errors": dict.fromkeys(metrics, error.code),
        }  # fmt: skip
    completion = answer.completion
    abstention = _judged(lambda: judge.abstained(answer.text))
    faithfulness = _judged(lambda: judge.faithfulness(answer.text, hits))
    coverage = (  # an uploaded document's questions carry no key points (ADR 0014)
        _judged(lambda: judge.coverage(answer.text, question.key_points))
        if question.answerable and question.key_points
        else None
    )
    abstained = None if abstention.score is None else abstention.score == 1.0
    correct, false = abstention_scores(bool(question.answerable), abstained)
    abstention_key = "false_abstention" if question.answerable else "correct_abstention"
    scores = {
        "faithfulness": faithfulness.score,
        "coverage": coverage.score if coverage else None,
        "correct_abstention": correct,
        "false_abstention": false,
    }
    errors = {
        "faithfulness": faithfulness.error,
        "coverage": coverage.error if coverage else None,
        abstention_key: abstention.error,
    }
    return {
        **base,
        "answer": answer.text,
        "citations": answer.citations,
        "generation": {"model": completion.model, "input_tokens": completion.input_tokens,
                       "output_tokens": completion.output_tokens,
                       "latency_ms": completion.latency_ms, "cached": completion.cached,
                       "error": None},
        "judges": {"faithfulness": _judge_block(faithfulness), "coverage": _judge_block(coverage),
                   "abstention": _judge_block(abstention)},
        "scores": scores,
        "errors": {k: v for k, v in errors.items() if v},
    }  # fmt: skip
