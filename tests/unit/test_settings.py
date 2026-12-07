"""Settings are read from the environment and validated at boot."""

import pytest
from pydantic import ValidationError

from ragbench.config import Settings

ENV = {
    "LLM_BASE_URL": "https://models.example/v1",
    "LLM_API_KEY": "sk-very-secret",
    "GEN_MODEL": "gen-small",
    "JUDGE_MODEL": "judge-large",
    "EMBED_PROVIDER": "local",
    "DATABASE_URL": "postgresql://rb:rb@localhost:5432/rb",
}


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    return monkeypatch


def load() -> Settings:
    return Settings(_env_file=None)  # type: ignore[call-arg]


def test_settings_are_read_from_the_environment(env: pytest.MonkeyPatch) -> None:
    settings = load()
    assert settings.llm_base_url == ENV["LLM_BASE_URL"]
    assert settings.llm_api_key.get_secret_value() == ENV["LLM_API_KEY"]
    assert settings.gen_model == "gen-small"
    assert settings.judge_model == "judge-large"
    assert settings.embed_provider == "local"
    assert settings.database_url == ENV["DATABASE_URL"]


def test_provider_key_is_never_printed(env: pytest.MonkeyPatch) -> None:
    settings = load()
    assert ENV["LLM_API_KEY"] not in repr(settings)
    assert ENV["LLM_API_KEY"] not in str(settings)
    assert ENV["LLM_API_KEY"] not in settings.model_dump_json()


def test_judge_equal_to_generator_is_refused(env: pytest.MonkeyPatch) -> None:
    env.setenv("JUDGE_MODEL", ENV["GEN_MODEL"])
    with pytest.raises(ValidationError, match="judge model must differ"):
        load()


def test_indexing_needs_no_llm_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", ENV["DATABASE_URL"])
    settings = load()
    assert settings.gen_model is None
    assert settings.judge_model is None
    assert settings.llm_api_key is None
    assert settings.embed_model == "intfloat/multilingual-e5-small"


def test_a_copied_env_example_with_empty_values_loads_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in [*ENV, "EMBED_MODEL"]:
        monkeypatch.setenv(name, "")
    settings = load()
    assert settings.embed_provider == "local"
    assert settings.database_url.startswith("postgresql://")
    assert settings.gen_model is None


def test_unknown_embedding_provider_is_refused(env: pytest.MonkeyPatch) -> None:
    env.setenv("EMBED_PROVIDER", "carrier-pigeon")
    with pytest.raises(ValidationError):
        load()
