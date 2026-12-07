"""Building an index from a corpus: chunk, embed (cached), store."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from ragbench import cli, factory
from ragbench.config import IndexConfig
from ragbench.embeddings import CachedEmbedder
from ragbench.ingest import Document
from ragbench.retrieval import StaleIndex, build_index
from ragbench.store.memory import MemoryStore
from tests.fakes import FakeEmbedder

TEXT = " ".join(f"Art. {i}. O consumidor tem o direito número {i}." for i in range(40))
DOCS = [Document("cdc", TEXT, "cdc.txt", {})]
INDEX = IndexConfig(chunk_size=200, overlap=50, embedding_model="fake-embedder")


def test_building_an_index_stores_every_chunk(tmp_path: Path) -> None:
    store = MemoryStore()
    report = build_index(DOCS, INDEX, CachedEmbedder(FakeEmbedder(), tmp_path / "c"), store)
    assert report.chunks > 1
    assert report.added == report.chunks
    assert report.embedded == report.chunks


def test_rebuilding_after_a_reset_embeds_nothing(tmp_path: Path) -> None:
    inner = FakeEmbedder()
    build_index(DOCS, INDEX, CachedEmbedder(inner, tmp_path / "c"), MemoryStore())
    calls = len(inner.calls)

    report = build_index(DOCS, INDEX, CachedEmbedder(inner, tmp_path / "c"), MemoryStore())

    assert len(inner.calls) == calls
    assert report.embedded == 0
    assert report.added == report.chunks


def test_an_index_built_from_another_version_of_the_corpus_is_refused(tmp_path: Path) -> None:
    store = MemoryStore()
    embedder = CachedEmbedder(FakeEmbedder(), tmp_path / "c")
    build_index(DOCS, INDEX, embedder, store)
    edited = [Document("cdc", "Texto novo. " + TEXT, "cdc.txt", {})]

    with pytest.raises(StaleIndex, match="--reset"):
        build_index(edited, INDEX, embedder, store)


def test_index_from_the_command_line_twice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "cdc.txt").write_text(DOCS[0].text)
    store, inner = MemoryStore(), FakeEmbedder("intfloat/multilingual-e5-small")
    monkeypatch.setattr(factory, "open_store", lambda settings: store)
    monkeypatch.setattr(factory, "base_embedder", lambda settings, spec=None: inner)
    monkeypatch.setenv("DATABASE_URL", "postgresql://rb@localhost/rb")
    args = ["index", "--corpus", str(tmp_path / "corpus"), "--chunk-size", "200",
            "--overlap", "0", "--cache", str(tmp_path / "cache.sqlite")]  # fmt: skip

    first = CliRunner().invoke(cli.app, args)
    second = CliRunner().invoke(cli.app, args)

    assert first.exit_code == 0, first.output
    assert "newly embedded: 0" not in first.output
    assert second.exit_code == 0, second.output
    assert "newly embedded: 0" in second.output
    assert "added: 0" in second.output
