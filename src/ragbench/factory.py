"""Build the configured embedder and store from Settings (used by the CLI, runner and API)."""

from pathlib import Path

from ragbench.config import Settings
from ragbench.embeddings import CachedEmbedder, Embedder, LocalE5, OpenAICompatEmbeddings
from ragbench.errors import RagbenchError
from ragbench.llm import LLMClient, OpenAIChatBackend
from ragbench.store.base import VectorStore
from ragbench.store.pgvector import PgVectorStore

EMBEDDING_CACHE = Path(".cache/embeddings.sqlite")


LLM_CACHE = Path(".cache/llm.sqlite")


class MissingSetting(RagbenchError):
    def __init__(self, detail: str) -> None:
        super().__init__("config_missing", detail)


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


def llm_client(settings: Settings, cache: Path = LLM_CACHE) -> LLMClient:
    missing = [
        name
        for name, value in (
            ("LLM_BASE_URL", settings.llm_base_url),
            ("GEN_MODEL", settings.gen_model),
        )
        if not value
    ]
    if missing:
        raise MissingSetting(f"set {', '.join(missing)} to call a model")
    assert settings.llm_base_url is not None
    # Local servers such as Ollama ignore the key; the SDK still needs a non-empty one.
    key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else "unused"
    return LLMClient(OpenAIChatBackend(settings.llm_base_url, key), cache)
