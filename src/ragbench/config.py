"""Runtime settings, read from the environment (and `.env`) and validated at boot."""

from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EmbedProvider = Literal["local", "openai"]


class Settings(BaseSettings):
    """Provider endpoints and models. The API key is a secret: never printed or dumped."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_base_url: str
    llm_api_key: SecretStr
    gen_model: str
    judge_model: str
    embed_provider: EmbedProvider = "local"
    database_url: str = "postgresql://ragbench:ragbench@localhost:5432/ragbench"

    @model_validator(mode="after")
    def _judge_is_not_the_generator(self) -> Self:
        if self.judge_model == self.gen_model:
            raise ValueError("judge model must differ from the generator model")
        return self
