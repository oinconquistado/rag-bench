"""The in-memory store: exact cosine search, used by unit tests and as the reference."""

import pytest

from ragbench.chunking import Chunk
from ragbench.config import IndexConfig
from ragbench.store.base import IndexMissing
from ragbench.store.memory import MemoryStore

INDEX = IndexConfig(chunk_size=500, overlap=0, embedding_model="fake")


def chunk(i: int) -> Chunk:
    return Chunk("cdc", i * 10, i * 10 + 5, f"t{i}")


def test_the_store_returns_the_closest_passages_first() -> None:
    store = MemoryStore()
    added = store.add(INDEX, [chunk(0), chunk(1), chunk(2)], [[1, 0], [0.6, 0.8], [0, 1]])

    hits = store.search(INDEX, [0.8, 0.6], top_k=2)

    assert added == 3
    assert [h.chunk.chunk_id for h in hits] == ["cdc:10:15", "cdc:0:5"]
    assert hits[0].score > hits[1].score
    assert (hits[0].chunk.start, hits[0].chunk.end) == (10, 15)


def test_ties_are_broken_by_chunk_id() -> None:
    store = MemoryStore()
    store.add(INDEX, [chunk(2), chunk(1)], [[1, 0], [1, 0]])
    assert [h.chunk.chunk_id for h in store.search(INDEX, [1, 0], top_k=2)] == [
        "cdc:10:15",
        "cdc:20:25",
    ]


def test_adding_the_same_chunk_twice_adds_nothing() -> None:
    store = MemoryStore()
    store.add(INDEX, [chunk(0)], [[1, 0]])
    assert store.add(INDEX, [chunk(0)], [[1, 0]]) == 0


def test_indexes_are_kept_apart() -> None:
    store = MemoryStore()
    other = IndexConfig(chunk_size=1000, overlap=0, embedding_model="fake")
    store.add(INDEX, [chunk(0)], [[1, 0]])
    with pytest.raises(IndexMissing):
        store.search(other, [1, 0], top_k=3)
