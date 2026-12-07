"""Stage 1: retrieval for every config, no model calls; then the stage-2 shortlist."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from ragbench.config import GridConfig, IndexConfig, RunConfig
from ragbench.embeddings import CachedEmbedder
from ragbench.golden import Question, locate_evidence
from ragbench.ingest import Document
from ragbench.metrics.retrieval import Span, covers, retrieval_scores
from ragbench.retrieval import build_index, retrieve
from ragbench.store.base import VectorStore


def run_retrieval(
    grid: GridConfig,
    questions: Sequence[Question],
    docs: Mapping[str, Document],
    embedder: CachedEmbedder,
    store: VectorStore,
) -> list[dict[str, Any]]:
    """One row per (config, question). Each index is built once and searched once per
    question with the largest top-k; smaller k are prefixes of that ranking."""
    by_index: dict[IndexConfig, list[RunConfig]] = defaultdict(list)
    for config in grid.run_configs():
        by_index[config.index].append(config)
    evidence = {q.id: locate_evidence(q, docs) for q in questions}
    rows = []
    for index, configs in sorted(by_index.items(), key=lambda item: item[0].table_name):
        build_index(list(docs.values()), index, embedder, store)
        deepest = max(c.top_k for c in configs)
        for q in questions:
            hits = retrieve(q.question, index, embedder, store, deepest)
            for config in configs:
                top = hits[: config.top_k]
                spans = [Span(h.chunk.doc_id, h.chunk.start, h.chunk.end) for h in top]
                scores = retrieval_scores(
                    spans, evidence[q.id], config.top_k, grid.coverage_threshold
                )
                rows.append(
                    {
                        "config_id": config.config_id,
                        "question_id": q.id,
                        "split": q.split,
                        "category": q.category,
                        "answerable": q.answerable,
                        "evidence": [vars(e) for e in evidence[q.id]],
                        "retrieved": [
                            {
                                "chunk_id": h.chunk.chunk_id,
                                "doc": h.chunk.doc_id,
                                "start": h.chunk.start,
                                "end": h.chunk.end,
                                "score": h.score,
                                "covers_evidence": any(
                                    covers(span, e, grid.coverage_threshold) for e in evidence[q.id]
                                ),
                            }
                            for h, span in zip(top, spans, strict=True)
                        ],
                        "retrieval": None if scores is None else vars(scores),
                    }
                )
    return sorted(rows, key=lambda r: (r["config_id"], r["question_id"]))


def shortlist(grid: GridConfig, rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """Config ids for stage 2: all of them, or the best `size` by mean metric on the
    shortlist split (ties by config id)."""
    ids = sorted({c.config_id for c in grid.run_configs()})
    if grid.shortlist is None:
        return ids
    rule = grid.shortlist
    means = {}
    for config_id in ids:
        values = [
            r["retrieval"][rule.metric]
            for r in rows
            if r["config_id"] == config_id and r["split"] == rule.split and r["retrieval"]
        ]
        means[config_id] = sum(values) / len(values) if values else 0.0
    return sorted(ids, key=lambda c: (-means[c], c))[: rule.size]
