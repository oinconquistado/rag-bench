"""`ragbench ask` prints the answer and the passages it came from."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from ragbench import cli, factory
from ragbench.config import IndexConfig, Settings
from ragbench.embeddings import CachedEmbedder
from ragbench.ingest import Document
from ragbench.llm import LLMClient
from ragbench.retrieval import build_index
from ragbench.store.memory import MemoryStore
from tests.fakes import FakeEmbedder, FakeLLM

TEXT = "Art. 49. O consumidor pode desistir do contrato no prazo de sete dias."


def test_ask_from_the_command_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, inner = MemoryStore(), FakeEmbedder("fake-embedder")
    index = IndexConfig(chunk_size=1000, overlap=0, embedding_model="fake-embedder")
    embedder = CachedEmbedder(inner, tmp_path / "emb.sqlite")
    build_index([Document("cdc", TEXT, "cdc.txt", {})], index, embedder, store)
    backend = FakeLLM(["Sim, em até sete dias [1]."])
    monkeypatch.setattr(factory, "open_store", lambda settings: store)
    monkeypatch.setattr(factory, "base_embedder", lambda settings, spec=None: inner)
    monkeypatch.setattr(
        factory, "llm_client", lambda settings: LLMClient(backend, tmp_path / "llm.sqlite")
    )
    for name, value in {"EMBED_MODEL": "fake-embedder", "GEN_MODEL": "gen",
                        "LLM_BASE_URL": "https://llm.example/v1"}.items():  # fmt: skip
        monkeypatch.setenv(name, value)

    result = CliRunner().invoke(
        cli.app,
        ["ask", "posso desistir da compra?", "--chunk-size", "1000", "--top-k", "5",
         "--cache", str(tmp_path / "emb.sqlite")],
    )  # fmt: skip

    assert result.exit_code == 0, result.output
    assert "Sim, em até sete dias [1]." in result.output
    assert "[1] cdc 0-" in result.output
    assert "Art. 49" in result.output


def test_ask_without_llm_settings_exits_with_the_code_only() -> None:
    result = CliRunner().invoke(cli.app, ["ask", "posso devolver?"])
    assert result.exit_code == 1
    assert "config_missing" in result.output
    assert "Traceback" not in result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)


def test_ask_on_an_index_never_built_exits_with_the_code_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(factory, "open_store", lambda settings: MemoryStore())
    monkeypatch.setattr(factory, "base_embedder", lambda settings, spec=None: FakeEmbedder())
    monkeypatch.setenv("GEN_MODEL", "gen")
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "a-test-key")
    result = CliRunner().invoke(cli.app, ["ask", "posso devolver?", "--cache", str(tmp_path / "e")])
    assert result.exit_code == 1
    assert "index_missing" in result.output


def test_missing_llm_settings_are_named(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LLM_BASE_URL", "GEN_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(factory.MissingSetting) as raised:
        factory.llm_client(Settings(_env_file=None))  # type: ignore[call-arg]
    assert raised.value.code == "config_missing"
    assert "LLM_BASE_URL" in str(raised.value)


def test_a_model_client_needs_its_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Models are remote only: a base URL without a key is refused, never sent a dummy key."""
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.example/v1")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(factory.MissingSetting) as raised:
        factory.llm_client(Settings(_env_file=None))  # type: ignore[call-arg]
    assert raised.value.code == "config_missing"
    assert "LLM_API_KEY" in str(raised.value)
    assert "LLM_BASE_URL" not in str(raised.value)
