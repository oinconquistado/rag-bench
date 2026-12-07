"""Runtime settings (env and `.env`, validated at boot) and the index configuration."""

import hashlib
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EmbedProvider = Literal["local", "openai"]
DEFAULT_EMBED_MODEL = "intfloat/multilingual-e5-small"


class Settings(BaseSettings):
    """Endpoints and models. LLM fields are optional so indexing needs none of them.

    The API key is a secret: never printed or dumped.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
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
