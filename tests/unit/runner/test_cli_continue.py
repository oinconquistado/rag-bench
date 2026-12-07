"""The daily job's contract through the CLI: exit codes, and what --continue continues."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from ragbench import cli, factory
from ragbench.llm import LLMClient, LLMError
from ragbench.store.memory import MemoryStore
from tests.fakes import FakeEmbedder, FakeLLM
from tests.unit.runner.conftest import respond
from tests.unit.runner.test_cli_run import write_grid


@pytest.fixture
def backend(monkeypatch: pytest.MonkeyPatch, world: Path) -> FakeLLM:
    store, fake = MemoryStore(), FakeLLM(responder=respond)
    monkeypatch.setattr(factory, "open_store", lambda settings: store)
    monkeypatch.setattr(factory, "base_embedder", lambda settings, spec=None: FakeEmbedder())
    monkeypatch.setattr(factory, "llm_client", lambda settings, cache=None, limits=None:
                        LLMClient(fake, world / "llm.sqlite", sleep=lambda s: None))  # fmt: skip
    return fake


def run(world: Path, *args: str) -> tuple[int, str]:
    result = CliRunner().invoke(
        cli.app, ["run", str(write_grid(world)), "--runs-dir", str(world / "runs"), *args]
    )
    return result.exit_code, result.output


def line(output: str, key: str) -> str:
    return next(x.split(": ", 1)[1] for x in output.splitlines() if x.startswith(f"{key}: "))


def test_a_budget_stop_exits_3_and_continue_finishes_the_same_run(
    world: Path, backend: FakeLLM
) -> None:
    code, output = run(world, "--max-calls", "4", "--stop-at-budget")
    assert code == 3, output
    assert "budget_reached" in output
    stopped = line(output, "started")
    code, output = run(world, "--continue", "--max-calls", "100")
    assert code == 0, output
    assert line(output, "continued") == stopped
    assert line(output, "status") == "completed"


def test_a_failing_provider_exits_4(world: Path, backend: FakeLLM) -> None:
    backend.responder = lambda request: LLMError("llm_server_error")
    code, output = run(world, "--max-calls", "100")
    assert code == 4, output
    assert "llm_server_error" in output


def test_continue_after_a_complete_grid_starts_a_new_run_from_cache(
    world: Path, backend: FakeLLM
) -> None:
    code, first = run(world, "--max-calls", "100")
    assert code == 0, first
    code, second = run(world, "--continue", "--max-calls", "100")
    assert code == 0, second
    assert line(second, "started") != line(first, "started")
    assert line(second, "units").endswith("calls: 0")
