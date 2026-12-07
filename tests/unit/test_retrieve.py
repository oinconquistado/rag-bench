"""Retrieving passages for a question from an index config."""

from pathlib import Path

import pytest

from ragbench.config import IndexConfig
from ragbench.embeddings import CachedEmbedder
from ragbench.ingest import Document
from ragbench.retrieval import build_index, retrieve
from ragbench.store.base import IndexMissing
from ragbench.store.memory import MemoryStore
from tests.fakes import FakeEmbedder

TEXT = (
    "Art. 49. O consumidor pode desistir do contrato no prazo de sete dias.\n\n"
    "Art. 50. A garantia contratual é complementar à legal.\n\n"
    "Art. 51. São nulas as cláusulas abusivas."
)
INDEX = IndexConfig(chunk_size=80, overlap=0, embedding_model="fake-embedder")


def test_retrieving_passages_for_a_question(tmp_path: Path) -> None:
    inner = FakeEmbedder()
    embedder = CachedEmbedder(inner, tmp_path / "c")
    store = MemoryStore()
    build_index([Document("cdc", TEXT, "cdc.txt", {})], INDEX, embedder, store)

    hits = retrieve("garantia contratual complementar", INDEX, embedder, store, top_k=2)

    assert len(hits) == 2
    assert "garantia" in hits[0].chunk.text
    assert hits[0].score >= hits[1].score
    assert inner.calls[-1] == ("query", ["garantia contratual complementar"])


def test_retrieving_from_an_index_that_does_not_exist(tmp_path: Path) -> None:
    embedder = CachedEmbedder(FakeEmbedder(), tmp_path / "c")
    with pytest.raises(IndexMissing) as raised:
        retrieve("qualquer", INDEX, embedder, MemoryStore(), top_k=3)
    assert raised.value.code == "index_missing"
