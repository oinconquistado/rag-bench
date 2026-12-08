"""A tiny world for runner tests: corpus, golden set, grid, fakes answering by content."""

import json
import re
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ragbench import factory
from ragbench.config import GridConfig
from ragbench.embeddings import CachedEmbedder
from ragbench.generate import ABSTENTION
from ragbench.llm import ChatRequest, LLMClient, LLMError
from ragbench.prompts import load
from ragbench.runner import RunDeps
from ragbench.store.memory import MemoryStore
from tests.fakes import FakeEmbedder, FakeLLM

CORPUS = (
    "Art. 49. O consumidor pode desistir do contrato no prazo de sete dias a contar da "
    "assinatura sempre que a compra ocorrer fora do estabelecimento comercial.\n\n"
    "Art. 26. O direito de reclamar pelos vícios aparentes caduca em trinta dias para "
    "produtos não duráveis e noventa dias para produtos duráveis.\n\n"
    "Art. 42. Na cobrança de débitos o consumidor inadimplente não será exposto a ridículo "
    "nem submetido a constrangimento ou ameaça.\n\n"
    "Art. 50. A garantia contratual é complementar à legal e será conferida por termo escrito."
)


def question(qid: str, text: str, quote: str | None, split: str, category: str = "factual") -> str:
    if quote is None:
        return (f"- {{id: {qid}, question: \"{text}\", category: nao_respondivel, "
                f"answerable: false, split: {split}, reviewed: true}}\n")  # fmt: skip
    return (
        f'- {{id: {qid}, question: "{text}", category: {category}, answerable: true, '
        f'expected_answer: "x", key_points: ["um", "dois"], '
        f'evidence: [{{doc: cdc, quote: "{quote}"}}], split: {split}, reviewed: true}}\n'
    )


GOLDEN = (
    question("q001", "posso desistir da compra fora do estabelecimento?",
             "pode desistir do contrato no prazo de sete dias", "test")
    + question("q002", "qual o prazo para reclamar de vício aparente?",
               "caduca em trinta dias", "test")
    + question("q003", "a empresa pode me expor ao ridículo na cobrança?",
               "não será exposto a ridículo", "test")
    + question("q004", "qual o prazo de reembolso de passagem aérea?", None, "test")
    + question("q005", "a garantia contratual substitui a legal?",
               "A garantia contratual é complementar à legal", "dev")
    + question("q006", "posso desistir de compra por telefone?",
               "pode desistir do contrato no prazo de sete dias", "dev")
    + "- {id: q007, question: \"nao revisada\", category: nao_respondivel, answerable: false, "
    "split: test}\n"
)  # fmt: skip


def respond(request: ChatRequest) -> str:
    """Deterministic answers chosen by which prompt is asking."""
    system = request.messages[0]["content"]
    last = request.messages[-1]["content"]
    if system == load("generate_system"):
        return ABSTENTION if "passagem" in last else "Sim, conforme o trecho [1]."
    if system == load("judge_abstention_system"):
        return json.dumps({"abstained": ABSTENTION in last})
    if system == load("judge_faithfulness_system"):
        return json.dumps({"claims": [{"claim": "a", "supported": True},
                                      {"claim": "b", "supported": "[2]" in last}]})  # fmt: skip
    points = re.findall(r"^\d+\. (.+)$", last, re.MULTILINE)
    return json.dumps({"key_points": [{"key_point": p, "covered": i == 0}
                                      for i, p in enumerate(points)]})  # fmt: skip


class Clock:
    """Per-thread fake clock: every call measures 250 ms, however threads interleave."""

    def __init__(self) -> None:
        self._local = threading.local()

    def __call__(self) -> float:
        self._local.now = getattr(self._local, "now", 0.0) + 0.25
        return float(self._local.now)


@pytest.fixture
def world(tmp_path: Path) -> Path:
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "cdc.txt").write_text(CORPUS, encoding="utf-8")
    (tmp_path / "golden.yaml").write_text(GOLDEN, encoding="utf-8")
    return tmp_path


def make_grid(world: Path, **overrides: object) -> GridConfig:
    base = {
        "name": "t",
        "corpus": str(world / "corpus"),
        "golden": str(world / "golden.yaml"),
        "split": "test",
        "embedding": {"provider": "local", "model": "fake-embedder"},
        "generator": {"model": "gen"},
        "judge": {"model": "judge"},
        "grid": {"chunk_size": [120, 400], "overlap": [0], "top_k": [1, 2]},
        "shortlist": {"size": 2, "metric": "recall", "split": "dev"},
        "limits": {"concurrency": 1, "max_calls": 1000, "breaker_failures": 2},
    }
    return GridConfig.model_validate({**base, **overrides})


def make_deps(
    world: Path, backend: FakeLLM | None = None, cache: str = "cache", llm: bool = True
) -> RunDeps:
    ticks = iter(range(10_000))
    client = None
    if llm:
        client = LLMClient(
            backend or FakeLLM(responder=respond),
            world / cache / "llm.sqlite",
            sleep=lambda s: None,
            clock=Clock(),
        )
    return RunDeps(
        embedder=CachedEmbedder(FakeEmbedder(), world / cache / "emb.sqlite"),
        store=MemoryStore(),
        llm=client,
        provider="fake",
        now=lambda: datetime(2026, 12, 7, tzinfo=UTC) + timedelta(seconds=next(ticks)),
    )


def failing_after(limit: int) -> FakeLLM:
    """Healthy for the first `limit` successful calls, then a provider down."""
    state = {"ok": 0}

    def responder(request: ChatRequest) -> "str | LLMError":
        if state["ok"] >= limit:
            return LLMError("llm_server_error")
        state["ok"] += 1
        return respond(request)

    return FakeLLM(responder=responder)


@pytest.fixture
def backend(monkeypatch: pytest.MonkeyPatch, world: Path) -> FakeLLM:
    store, fake = MemoryStore(), FakeLLM(responder=respond)
    monkeypatch.setattr(factory, "open_store", lambda settings: store)
    monkeypatch.setattr(factory, "base_embedder", lambda settings, spec=None: FakeEmbedder())
    monkeypatch.setattr(factory, "llm_client", lambda settings, cache=None, limits=None:
                        LLMClient(fake, world / "llm.sqlite", sleep=lambda s: None))  # fmt: skip
    return fake
