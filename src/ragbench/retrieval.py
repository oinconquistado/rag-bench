"""Building an index for an IndexConfig (retrieve() joins in Phase 3)."""

from collections.abc import Sequence
from dataclasses import dataclass

from ragbench.chunking import FixedChunker
from ragbench.config import IndexConfig
from ragbench.embeddings import CachedEmbedder
from ragbench.ingest import Document
from ragbench.store.base import VectorStore


@dataclass(frozen=True)
class IndexReport:
    chunks: int
    embedded: int  # cache misses: vectors actually computed
    added: int  # rows new to the store


def build_index(
    docs: Sequence[Document], index: IndexConfig, embedder: CachedEmbedder, store: VectorStore
) -> IndexReport:
    chunker = FixedChunker(index.chunk_size, index.overlap)
    chunks = [c for doc in docs for c in chunker.chunk(doc)]
    misses_before = embedder.misses
    vectors = embedder.embed([c.text for c in chunks], "passage")
    added = store.add(index, chunks, vectors)
    return IndexReport(len(chunks), embedder.misses - misses_before, added)
