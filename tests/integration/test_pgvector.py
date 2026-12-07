"""Connector smoke and search quality against the pgvector database (docker compose)."""

import pytest

from ragbench.config import IndexConfig
from ragbench.embeddings import CachedEmbedder
from ragbench.errors import RagbenchError
from ragbench.ingest import Document
from ragbench.retrieval import build_index
from ragbench.store.base import IndexMissing
from ragbench.store.memory import MemoryStore
from ragbench.store.pgvector import PgVectorStore

pytestmark = pytest.mark.integration

QUESTIONS = [
    "prazo para desistir de compra feita fora do estabelecimento",
    "produto veio com defeito, qual o prazo para reclamar?",
    "o que é consumidor?",
    "publicidade enganosa é proibida?",
    "cobrança de dívida pode expor o consumidor ao ridículo?",
    "banco de dados de proteção ao crédito",
    "garantia contratual",
    "superendividamento",
]


def test_an_unreachable_database_is_a_code() -> None:
    with pytest.raises(RagbenchError) as raised:
        PgVectorStore("postgresql://rb:rb@localhost:1/rb")
    assert raised.value.code == "db_unreachable"


def test_a_missing_index_is_reported(pg: PgVectorStore) -> None:
    never_built = IndexConfig(chunk_size=7, overlap=0, embedding_model="never-built")
    with pytest.raises(IndexMissing):
        pg.search(never_built, [0.0] * 384, top_k=1)
    assert pg.chunk_ids(never_built) == set()


def test_an_obvious_question_finds_its_article(
    pg: PgVectorStore, e5: CachedEmbedder, cdc: list[Document], index: IndexConfig
) -> None:
    build_index(cdc, index, e5, pg)
    query = e5.embed([QUESTIONS[0]], "query")[0]
    top = pg.search(index, query, top_k=1)
    assert "Art. 49" in top[0].chunk.text


@pytest.mark.parametrize(("size", "overlap"), [(1000, 0), (500, 200)])
def test_pgvector_agrees_with_exact_search(
    pg: PgVectorStore, e5: CachedEmbedder, cdc: list[Document], size: int, overlap: int
) -> None:
    index = IndexConfig(chunk_size=size, overlap=overlap, embedding_model=e5.model_id)
    exact = MemoryStore()
    build_index(cdc, index, e5, pg)
    build_index(cdc, index, e5, exact)
    for vector in e5.embed(QUESTIONS, "query"):
        approx_ids = [h.chunk.chunk_id for h in pg.search(index, vector, top_k=5)]
        exact_ids = [h.chunk.chunk_id for h in exact.search(index, vector, top_k=5)]
        assert approx_ids == exact_ids
