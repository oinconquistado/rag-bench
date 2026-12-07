"""The VectorStore protocol shared by pgvector and the in-memory store."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from ragbench.chunking import Chunk
from ragbench.config import IndexConfig


@dataclass(frozen=True)
class ScoredChunk:
    chunk: Chunk
    score: float  # cosine similarity, higher is closer


class VectorStore(Protocol):
    def add(
        self, index: IndexConfig, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]
    ) -> int:
        """Store chunks not yet in the index; return how many were new."""
        ...

    def search(self, index: IndexConfig, vector: Sequence[float], top_k: int) -> list[ScoredChunk]:
        """The top_k closest chunks, by descending cosine, ties by chunk id."""
        ...

    def chunk_ids(self, index: IndexConfig) -> set[str]:
        """Ids of the chunks stored for this index (empty when it does not exist)."""
        ...

    def drop(self, index: IndexConfig) -> None: ...
