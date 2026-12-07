"""Build the configured embedder and store from Settings (used by the CLI, runner and API)."""

from pathlib import Path

from ragbench.config import Settings
from ragbench.embeddings import CachedEmbedder, Embedder, LocalE5, OpenAICompatEmbeddings
from ragbench.store.base import VectorStore
from ragbench.store.pgvector import PgVectorStore

EMBEDDING_CACHE = Path(".cache/embeddings.sqlite")


class MissingSetting(Exception):
    code = "config_missing"


def base_embedder(settings: Settings) -> Embedder:
    if settings.embed_provider == "local":
        return LocalE5(settings.embed_model)
    if settings.llm_base_url is None or settings.llm_api_key is None:
        raise MissingSetting("EMBED_PROVIDER=openai needs LLM_BASE_URL and LLM_API_KEY")
    key = settings.llm_api_key.get_secret_value()
    return OpenAICompatEmbeddings(settings.llm_base_url, key, settings.embed_model)


def embedder(settings: Settings, cache: Path = EMBEDDING_CACHE) -> CachedEmbedder:
    return CachedEmbedder(base_embedder(settings), cache)


def open_store(settings: Settings) -> VectorStore:
    return PgVectorStore(settings.database_url)
