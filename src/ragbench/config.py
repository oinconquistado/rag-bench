"""Runtime settings (env and `.env`, validated at boot) and the index configuration."""

import hashlib
import json
from itertools import product
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EmbedProvider = Literal["local", "openai"]
Split = Literal["dev", "test"]
RetrievalMetric = Literal["recall", "hit", "mrr"]
DEFAULT_EMBED_MODEL = "intfloat/multilingual-e5-small"


class Settings(BaseSettings):
    """Endpoints and models. LLM fields are optional so indexing needs none of them.

    The API key is a secret: never printed or dumped.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    ragbench_api_token: SecretStr | None = None  # the API answers model routes only with it
    # The scheduled evaluation (ragbench eval-job): off until the owner sets a daily budget;
    # it publishes the report only when the owner also turns publishing on (ADR 0013).
    ragbench_eval_max_calls: int | None = Field(default=None, gt=0)
    ragbench_publish: Literal["on", "off"] = "off"
    # The upload page (ADR 0014): the largest document accepted and how many questions.
    ragbench_upload_max_bytes: int = Field(default=50_000, gt=0)
    ragbench_upload_max_questions: int = Field(default=5, gt=0)
    gen_model: str | None = None
    judge_model: str | None = None
    embed_provider: EmbedProvider = "local"
    embed_model: str = DEFAULT_EMBED_MODEL
    database_url: str = "postgresql://ragbench:ragbench@localhost:5432/ragbench"

    @model_validator(mode="after")
    def _judge_is_not_the_generator(self) -> Self:
        if self.judge_model is not None and self.judge_model == self.gen_model:
            raise ValueError("judge model must differ from the generator model")
        return self


class GeneratorConfig(BaseModel):
    """How answers are generated: the grid's `generator` entry."""

    model_config = ConfigDict(frozen=True)

    model: str
    temperature: float = 0.0
    max_tokens: int = 512


class JudgeConfig(BaseModel):
    """The judge model: the grid's `judge` entry. Must differ from the generator."""

    model_config = ConfigDict(frozen=True)

    model: str
    temperature: float = 0.0
    max_tokens: int | None = None  # unset: reasoning models need room
    json_mode: bool = True  # ask the provider for a JSON object; Pydantic validates anyway


class IndexConfig(BaseModel):
    """What determines an index: reused across every top-k of the grid."""

    model_config = ConfigDict(frozen=True)

    chunker: Literal["fixed"] = "fixed"
    chunk_size: int
    overlap: int
    embedding_model: str

    @property
    def table_name(self) -> str:
        model = hashlib.sha256(self.embedding_model.encode()).hexdigest()[:12]
        return f"rb_{self.chunker}_{self.chunk_size}_{self.overlap}_{model}"


class RunConfig(BaseModel):
    """One cell of the grid: an index and how many passages reach the generator."""

    model_config = ConfigDict(frozen=True)

    index: IndexConfig
    top_k: int

    @property
    def config_id(self) -> str:
        i = self.index
        return f"{i.chunker}-{i.chunk_size}-{i.overlap}-k{self.top_k}"


class EmbeddingSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: EmbedProvider = "local"
    model: str = DEFAULT_EMBED_MODEL


class GridAxes(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    chunker: list[Literal["fixed"]] = ["fixed"]
    chunk_size: list[int]
    overlap: list[int]
    top_k: list[int]


class Shortlist(BaseModel):
    """Stage 2 runs only the best `size` configs of stage 1, chosen on `split` (ADR 0002)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    size: int
    metric: RetrievalMetric = "recall"
    split: Split = "dev"


class Limits(BaseModel):
    """How a run spends calls. Not part of the grid hash: changing them moves no number."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    concurrency: int = 2
    requests_per_minute: float | None = None
    max_calls: int = 60  # the eval smoke's size: 15 questions x 4 calls
    breaker_failures: int = 3


class Price(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    input_per_mtok: float = 0.0
    output_per_mtok: float = 0.0


class GridConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")  # part of a run id
    questions: list[str] | None = None  # evaluate exactly these ids of `split` (the smoke)
    corpus: Path
    golden: Path
    split: Split = "test"
    embedding: EmbeddingSpec = EmbeddingSpec()
    generator: GeneratorConfig
    judge: JudgeConfig
    grid: GridAxes
    coverage_threshold: float = 0.5
    shortlist: Shortlist | None = None
    limits: Limits = Limits()
    pricing: dict[str, Price] = {}
    seed: int = 42

    @model_validator(mode="after")
    def _judge_is_not_the_generator(self) -> Self:
        if self.judge.model == self.generator.model:
            raise ValueError("judge model must differ from the generator model")
        return self

    def run_configs(self) -> list[RunConfig]:
        axes = self.grid
        configs = {
            RunConfig(
                index=IndexConfig(
                    chunker=chunker,
                    chunk_size=size,
                    overlap=overlap,
                    embedding_model=self.embedding.model,
                ),
                top_k=k,
            )
            for chunker, size, overlap, k in product(
                axes.chunker, axes.chunk_size, axes.overlap, axes.top_k
            )
        }
        return sorted(configs, key=lambda c: c.config_id)

    def grid_hash(self) -> str:
        """sha256 of everything but `limits`, which change how calls are spent, not numbers."""
        payload = self.model_dump(mode="json", exclude={"limits"})
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def load_grid(path: Path) -> GridConfig:
    return GridConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
