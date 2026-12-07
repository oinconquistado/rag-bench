"""Integration fixtures: the real e5 model and the pgvector database from docker compose."""

from pathlib import Path

import pytest

from ragbench.config import IndexConfig, Settings
from ragbench.embeddings import CachedEmbedder, LocalE5
from ragbench.ingest import Document, load_corpus
from ragbench.store.pgvector import PgVectorStore

ROOT = Path(__file__).resolve().parents[2]
E5 = "intfloat/multilingual-e5-small"


@pytest.fixture(scope="session")
def e5(tmp_path_factory: pytest.TempPathFactory) -> CachedEmbedder:
    return CachedEmbedder(LocalE5(E5), tmp_path_factory.mktemp("cache") / "emb.sqlite")


@pytest.fixture(scope="session")
def cdc() -> list[Document]:
    return load_corpus(ROOT / "data" / "corpus")


@pytest.fixture(scope="session")
def index() -> IndexConfig:
    return IndexConfig(chunk_size=1000, overlap=0, embedding_model=E5)


@pytest.fixture
def pg() -> PgVectorStore:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    return PgVectorStore(settings.database_url)
