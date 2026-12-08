"""Build the configured embedder and store from Settings (used by the CLI, runner and API)."""

from pathlib import Path

from ragbench.config import EmbeddingSpec, Limits, Settings
from ragbench.embeddings import CachedEmbedder, Embedder, LocalE5, OpenAICompatEmbeddings
from ragbench.errors import RagbenchError
from ragbench.llm import LLMClient, OpenAIChatBackend
from ragbench.store.base import VectorStore
from ragbench.store.pgvector import PgSiteStore, PgVectorStore
from ragbench.store.site import SiteStore

EMBEDDING_CACHE = Path(".cache/embeddings.sqlite")


LLM_CACHE = Path(".cache/llm.sqlite")


class MissingSetting(RagbenchError):
    def __init__(self, detail: str) -> None:
        super().__init__("config_missing", detail)


def base_embedder(settings: Settings, spec: EmbeddingSpec | None = None) -> Embedder:
    """The embedder named by a grid's spec, else by the settings."""
    provider = spec.provider if spec else settings.embed_provider
    model = spec.model if spec else settings.embed_model
    if provider == "local":
        return LocalE5(model)
    if settings.llm_base_url is None or settings.llm_api_key is None:
        raise MissingSetting("EMBED_PROVIDER=openai needs LLM_BASE_URL and LLM_API_KEY")
    key = settings.llm_api_key.get_secret_value()
    return OpenAICompatEmbeddings(settings.llm_base_url, key, model)


def embedder(
    settings: Settings, cache: Path = EMBEDDING_CACHE, spec: EmbeddingSpec | None = None
) -> CachedEmbedder:
    return CachedEmbedder(base_embedder(settings, spec), cache)


def open_store(settings: Settings) -> VectorStore:
    return PgVectorStore(settings.database_url)


def open_site_store(settings: Settings) -> SiteStore:
    return PgSiteStore(settings.database_url)


def llm_client(
    settings: Settings, cache: Path = LLM_CACHE, limits: Limits | None = None
) -> LLMClient:
    """Models are remote only (a hosted OpenAI-compatible API): its URL and key are required."""
    missing = [
        name
        for name, value in (
            ("LLM_BASE_URL", settings.llm_base_url),
            ("LLM_API_KEY", settings.llm_api_key),
        )
        if not value
    ]
    if missing or settings.llm_base_url is None or settings.llm_api_key is None:
        raise MissingSetting(f"set {' and '.join(missing)} to call a model")
    limits = limits or Limits()
    return LLMClient(
        OpenAIChatBackend(settings.llm_base_url, settings.llm_api_key.get_secret_value()),
        cache,
        concurrency=limits.concurrency,
        requests_per_minute=limits.requests_per_minute,
    )
