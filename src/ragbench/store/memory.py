"""Exact in-memory cosine search: unit tests and the reference for pgvector."""

import math
from collections.abc import Sequence

from ragbench.chunking import Chunk
from ragbench.config import IndexConfig
from ragbench.store.base import IndexMissing, ScoredChunk


class MemoryStore:
    def __init__(self) -> None:
        self._tables: dict[str, dict[str, tuple[Chunk, list[float]]]] = {}

    def add(
        self, index: IndexConfig, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]
    ) -> int:
        table = self._tables.setdefault(index.table_name, {})
        before = len(table)
        for chunk, vector in zip(chunks, vectors, strict=True):
            table.setdefault(chunk.chunk_id, (chunk, [float(x) for x in vector]))
        return len(table) - before

    def search(self, index: IndexConfig, vector: Sequence[float], top_k: int) -> list[ScoredChunk]:
        if index.table_name not in self._tables:
            raise IndexMissing(index.table_name)
        table = self._tables[index.table_name]
        scored = [ScoredChunk(chunk, _cosine(vector, v)) for chunk, v in table.values()]
        scored.sort(key=lambda s: (-s.score, s.chunk.chunk_id))
        return scored[:top_k]

    def chunk_ids(self, index: IndexConfig) -> set[str]:
        return set(self._tables.get(index.table_name, {}))

    def drop(self, index: IndexConfig) -> None:
        self._tables.pop(index.table_name, None)


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0
