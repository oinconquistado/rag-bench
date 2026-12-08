"""What every API route shares: the services built once from the grid and the env, the
access token check, the status of each error code and the page templates."""

import hmac
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends
from jinja2 import Environment, PackageLoader, StrictUndefined
from pydantic import SecretStr

from ragbench import factory
from ragbench.config import GeneratorConfig, GridConfig, JudgeConfig, Settings, load_grid
from ragbench.embeddings import CachedEmbedder
from ragbench.errors import RagbenchError
from ragbench.llm import LLMClient
from ragbench.store.base import VectorStore

GRID = Path("experiments/grid.yaml")
STATUS = {
    "access_denied": 401,
    "config_missing": 400,
    "index_missing": 409,
    "index_stale": 409,
    "run_not_found": 404,
    "static_not_found": 404,
    "db_unreachable": 503,
    "db_target_refused": 503,
    "budget_exceeded": 400,
    "evidence_not_found": 422,
    "upload_invalid": 422,
    "upload_too_large": 413,
}


@dataclass(frozen=True)
class Services:
    embedder: CachedEmbedder
    store: VectorStore
    llm: LLMClient | None  # none until the owner sets the provider key: model routes refuse
    embedding_model: str
    generator: GeneratorConfig
    judge: JudgeConfig | None
    configs: tuple[tuple[int, int, int], ...] = ()  # (chunk_size, overlap, top_k) offered
    api_token: SecretStr | None = None  # none configured: every model route is refused


def pages_grid(grid: GridConfig, settings: Settings) -> GridConfig:
    """The pages answer with GEN_MODEL and JUDGE_MODEL when set (a local model, ADR 0017),
    the grid's own otherwise; validated again, so the judge still differs from the generator.
    Runs read the grid file and never this."""
    named = {
        "generator": (grid.generator, settings.gen_model),
        "judge": (grid.judge, settings.judge_model),
    }
    update = {
        key: entry.model_dump() | {"model": model} for key, (entry, model) in named.items() if model
    }
    return GridConfig.model_validate(grid.model_dump() | update) if update else grid


def _llm_or_none(settings: Settings, grid: GridConfig) -> LLMClient | None:
    try:
        return factory.llm_client(settings, limits=grid.limits)
    except factory.MissingSetting:
        return None


@lru_cache(maxsize=1)
def get_services() -> Services:
    settings = Settings()
    grid = pages_grid(load_grid(GRID), settings)
    return Services(
        embedder=factory.embedder(settings, spec=grid.embedding),
        store=factory.open_store(settings),
        llm=_llm_or_none(settings, grid),
        embedding_model=grid.embedding.model,
        generator=grid.generator,
        judge=grid.judge,
        api_token=settings.ragbench_api_token,
        configs=tuple(
            sorted({(c.index.chunk_size, c.index.overlap, c.top_k) for c in grid.run_configs()})
        ),
    )


ServicesDep = Annotated[Services, Depends(get_services)]
templates = Environment(
    loader=PackageLoader("ragbench.api", "templates"),
    autoescape=True,
    undefined=StrictUndefined,
)


def authorize(services: Services, presented: str | None) -> None:
    """Closed by default: a request reaches the model only with the configured token."""
    expected = services.api_token.get_secret_value() if services.api_token else ""
    if (
        not expected
        or not presented
        or not hmac.compare_digest(presented.encode(), expected.encode())
    ):
        raise RagbenchError("access_denied")
