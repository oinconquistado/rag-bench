"""Retrieval metrics: deterministic, pure (no IO, no model).

A retrieved passage covers an evidence when it is in the same document and overlaps at
least `threshold` of the evidence's characters. Only the top-k passages count.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from ragbench.golden import LocatedEvidence

DEFAULT_COVERAGE_THRESHOLD = 0.5


@dataclass(frozen=True)
class Span:
    doc: str
    start: int
    end: int


@dataclass(frozen=True)
class RetrievalScores:
    recall: float  # Evidence Recall@k: share of evidences covered by the top-k
    hit: float  # Hit@k: 1 when at least one evidence is covered
    mrr: float  # 1 / rank of the first passage covering any evidence, 0 if none


def covers(passage: Span, evidence: LocatedEvidence, threshold: float) -> bool:
    if passage.doc != evidence.doc:
        return False
    overlap = min(passage.end, evidence.end) - max(passage.start, evidence.start)
    return overlap > 0 and overlap / (evidence.end - evidence.start) >= threshold


def retrieval_scores(
    ranked: Sequence[Span], evidence: Sequence[LocatedEvidence], k: int, threshold: float
) -> RetrievalScores | None:
    """None for a question without evidence (unanswerable): not applicable, never 0."""
    if not evidence:
        return None
    top = ranked[:k]
    covered = [e for e in evidence if any(covers(p, e, threshold) for p in top)]
    first = next(
        (rank for rank, p in enumerate(top, 1) if any(covers(p, e, threshold) for e in evidence)),
        None,
    )
    return RetrievalScores(
        recall=len(covered) / len(evidence),
        hit=1.0 if covered else 0.0,
        mrr=1.0 / first if first else 0.0,
    )
