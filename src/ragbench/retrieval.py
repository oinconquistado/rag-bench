"""Building an index for an IndexConfig and retrieving passages from it."""

from collections.abc import Sequence
from dataclasses import dataclass

from ragbench.chunking import FixedChunker
from ragbench.config import IndexConfig
from ragbench.embeddings import CachedEmbedder
from ragbench.errors import RagbenchError
from ragbench.ingest import Document
from ragbench.store.base import ScoredChunk, VectorStore


class StaleIndex(RagbenchError):
    def __init__(self, detail: str) -> None:
        super().__init__("index_stale", detail)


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
    stale = store.chunk_ids(index) - {c.chunk_id for c in chunks}
    if stale:
        raise StaleIndex(
            f"index {index.table_name} holds {len(stale)} chunks the current corpus does not"
            " produce (the corpus changed); rebuild it with --reset"
        )
    misses_before = embedder.misses
    vectors = embedder.embed([c.text for c in chunks], "passage")
    added = store.add(index, chunks, vectors)
    return IndexReport(len(chunks), embedder.misses - misses_before, added)


def retrieve(
    question: str, index: IndexConfig, embedder: CachedEmbedder, store: VectorStore, top_k: int
) -> list[ScoredChunk]:
    """The top_k passages closest to the question (embedded as a query)."""
    (vector,) = embedder.embed([question], "query")
    return store.search(index, vector, top_k)
